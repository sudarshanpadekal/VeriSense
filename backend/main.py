import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Response, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from dotenv import load_dotenv
from pathlib import Path
from uuid import UUID

# Load environment variables before importing pipeline
env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=env_path)

from pipeline import fetch_bluesky_posts, run_pipeline, validate_ai_configuration
from auth import get_current_user, router as auth_router
from history import persist_analysis_results, router as history_router
from profiles import router as profile_router
from learning_moments import generate_learning_moment, router as learning_moment_router


@asynccontextmanager
async def lifespan(_app):
    validate_ai_configuration()
    yield


app = FastAPI(title="VeriSense MVP API", lifespan=lifespan)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    expose_headers=["X-Analysis-History-Saved"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(history_router)
app.include_router(profile_router)
app.include_router(learning_moment_router)

app.mount(
    "/learning-moment-images",
    StaticFiles(directory=Path(__file__).resolve().parent / "static" / "learning-moments"),
    name="learning-moment-images",
)


class HandleRequest(BaseModel):
    handle: str
    limit: int = 5


class ManualPostsRequest(BaseModel):
    posts: list[str]


@app.get("/health")
def health():
    return {"status": "ok", "project": "VeriSense"}


@app.post("/api/scan/bluesky")
async def scan_bluesky(
    req: HandleRequest,
    response: Response,
    user=Depends(get_current_user),
    analysis_run_id: UUID | None = Header(default=None, alias="Idempotency-Key"),
):
    try:
        posts = await fetch_bluesky_posts(req.handle, req.limit)
        if not posts:
            raise HTTPException(status_code=404, detail="No public text posts found for this handle.")
        result = await run_pipeline(posts)
        history_saved = persist_analysis_results(
            user["_id"],
            result,
            source="bluesky",
            source_posts=posts,
            analysis_run_id=analysis_run_id,
        )
        response.headers["X-Analysis-History-Saved"] = str(history_saved).lower()
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/scan/manual")
async def scan_manual(
    req: ManualPostsRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    user=Depends(get_current_user),
    analysis_run_id: UUID | None = Header(default=None, alias="Idempotency-Key"),
):
    formatted = [{"text": p.strip(), "author": "Demo Feed"} for p in req.posts if p.strip()]
    if not formatted:
        raise HTTPException(status_code=400, detail="Provide at least one non-empty post.")
    result = await run_pipeline(formatted)
    history_saved = persist_analysis_results(
        user["_id"],
        result,
        source="manual",
        source_posts=formatted,
        analysis_run_id=analysis_run_id,
    )
    for item in result.get("eligible_posts", []):
        if item.get("analysisId"):
            background_tasks.add_task(
                generate_learning_moment,
                user["_id"],
                item["analysisId"],
                item["text"],
                item,
            )
    response.headers["X-Analysis-History-Saved"] = str(history_saved).lower()
    return result