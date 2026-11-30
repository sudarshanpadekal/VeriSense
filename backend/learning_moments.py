import asyncio
import json
import logging
import os
from pathlib import Path
from typing import TypeVar

from bson import ObjectId
from bson.errors import InvalidId
from dotenv import load_dotenv
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from auth import get_current_user
from database import get_database
from image_generation import (
    CloudflareWorkersAIError,
    generate_cartoon,
    topic_specific_guidance,
)


load_dotenv()

router = APIRouter(prefix="/api/learning-moments", tags=["learning moments"])
logger = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parent
IMAGE_DIR = BACKEND_DIR / "static" / "learning-moments"
IMAGE_DIR.mkdir(parents=True, exist_ok=True)

GEMINI_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
]


class LearningMomentContent(BaseModel):
    title: str = Field(description="A short, engaging educational title.")
    educational_explanation: str = Field(
        description="A concise evidence-grounded explanation of the misconception."
    )
    takeaway: str = Field(
        description="One memorable lesson for the user."
    )
    manipulation_technique: str = Field(
        description="The most relevant manipulation technique, or 'None detected'."
    )
    visual_scene_description: str = Field(
        description="Detailed 16:9 scene description for the professor and student."
    )
    chalkboard_content: list[str] = Field(
        description="Short accurate chalkboard headings, labels, or diagrams."
    )


class LearningMomentScene(BaseModel):
    visual_scene_description: str = Field(
        description="A detailed, topic-specific 16:9 scene description."
    )


class ImageContentValidation(BaseModel):
    is_relevant: bool = Field(
        description="Whether the main activity and objects clearly depict the intended lesson."
    )
    reason: str = Field(
        description="A concise explanation of the relevance decision and any needed correction."
    )


class ImageRelevanceError(RuntimeError):
    pass


GeminiResponse = TypeVar("GeminiResponse", bound=BaseModel)


def _update_learning_moment(analysis_id: ObjectId, user_id, update: dict) -> None:
    get_database().analyses.update_one(
        {"_id": analysis_id, "userId": user_id},
        {"$set": {"learningMoment": update}},
    )


def _image_mime_type(image_bytes: bytes) -> str:
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(image_bytes) >= 12 and image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "image/webp"
    raise RuntimeError("The generated cartoon has an unsupported image format.")


def _generate_gemini_response(
    prompt: str,
    response_schema: type[GeminiResponse],
    image_bytes: bytes | None = None,
) -> GeminiResponse:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found")

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=45_000),
    )
    contents: str | list[str | types.Part] = prompt
    if image_bytes is not None:
        contents = [
            prompt,
            types.Part.from_bytes(
                data=image_bytes,
                mime_type=_image_mime_type(image_bytes),
            ),
        ]

    last_error = None
    for model_name in GEMINI_MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=response_schema,
                    temperature=0.1 if image_bytes is not None else 0.45,
                ),
            )
            if not response.text:
                raise ValueError("Gemini returned an empty structured response.")
            return response_schema.model_validate_json(response.text)
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"Gemini Learning Moment generation failed: {last_error}")


def generate_educational_content(post_text: str, item: dict) -> LearningMomentContent:
    analysis = item.get("analysis", {})
    prompt = f"""
Create an additional Learning Moment for an existing VeriSense analysis.
Do not rewrite or repeat the existing explanation. Add a concise lesson and a
specific cartoon scene for this post only. Never invent scientific findings,
financial figures, evidence, or statistics.

Original post:
\"\"\"{post_text}\"\"\"

Extracted claim:
{analysis.get("extracted_claim", "Not available")}

Existing AI explanation (do not change or replace it):
{analysis.get("explanation", "Not available")}

Manipulation techniques:
{", ".join(analysis.get("manipulation_techniques", [])) or "None detected"}

Verdict:
{analysis.get("verdict", "Not available")}

Supporting evidence:
{json.dumps(item.get("supportingEvidence") or analysis.get("supporting_evidence") or [], ensure_ascii=False)}

Contradicting evidence:
{json.dumps(item.get("contradictingEvidence") or analysis.get("contradicting_evidence") or [], ensure_ascii=False)}

Retrieved evidence:
{json.dumps(item.get("evidence_links", []), ensure_ascii=False)}

Return short, accurate educational content. The visual scene must describe:
- a friendly elderly professor with white hair, white beard, round glasses,
  warm clothing, and expressive features
- a curious young student with a consistent appearance
- the professor explaining a specific relevant concept
- the student's reaction or question
- a classroom, relevant props, and short chalkboard text
"""
    return _generate_gemini_response(prompt, LearningMomentContent)


def generate_visual_scene_description(
    post_text: str,
    item: dict,
    content: dict,
) -> str:
    analysis = item.get("analysis", {})
    prompt = f"""
Create a detailed visual scene for one educational illustration. Use the actual
post and the already-generated Learning Moment below as the source of truth.
The scene must teach the lesson visually, not merely show two people standing
in a classroom. Describe concrete objects, the professor's teaching action,
the student's reaction, the central diagram or visual metaphor, and the
chalkboard arrangement in a coherent landscape 16:9 composition.

Original post:
{post_text}

Extracted claim:
{analysis.get("extracted_claim", "Not available")}

Existing analysis explanation:
{analysis.get("explanation", "Not available")}

Learning Moment title:
{content.get("title", "")}

Learning Moment lesson:
{content.get("educational_explanation", "")}

Takeaway:
{content.get("takeaway", "")}

Manipulation technique:
{content.get("manipulation_technique", "None detected")}

Exact short chalkboard labels to use:
{json.dumps(content.get("chalkboard_content", []), ensure_ascii=False)}

Topic-specific visual direction:
{topic_specific_guidance(content, post_text)}

Keep the recurring characters consistent: a friendly elderly professor with
fluffy white hair, a full white beard, round spectacles, a cream/brown tweed
jacket, and kind expressive eyes; the same curious young girl student with dark
chestnut hair in a high bun with soft bangs, a mustard-yellow sweater, and large
expressive eyes. Preserve these appearances on every image. Show the professor
demonstrating the specific mechanism or reasoning in the lesson, and the student
questioning or understanding the claim. Make the misleading claim visibly under
examination, not presented as proven fact. Include only props, activities, and
labels that are directly supported by this post and lesson. Never use a generic
scene, a scene from another topic, or invented statistics, evidence, labels, or
findings.
"""
    scene = _generate_gemini_response(prompt, LearningMomentScene)
    return scene.visual_scene_description


def validate_generated_image(
    image_bytes: bytes,
    post_text: str,
    item: dict,
    content: dict,
) -> ImageContentValidation:
    analysis = item.get("analysis", {})
    prompt = f"""
Judge whether this generated educational illustration visually matches the
specific post and lesson below. Check the main objects and activity, not just
whether it contains a professor, student, or classroom. Mark it relevant only
if its central subject directly depicts the lesson; unrelated major objects,
charts, terminology, or activities make it irrelevant. Do not reject it only
because small chalkboard lettering is imperfect.

Original post: {post_text}
Extracted claim: {analysis.get("extracted_claim", "Not available")}
Learning Moment title: {content.get("title", "")}
Lesson: {content.get("educational_explanation", "")}
Takeaway: {content.get("takeaway", "")}
Manipulation technique: {content.get("manipulation_technique", "None detected")}
Intended scene: {content.get("visual_scene_description", "")}
Expected chalkboard labels: {json.dumps(content.get("chalkboard_content", []), ensure_ascii=False)}

If the image is unrelated, explain the main mismatch and give a short,
concrete correction instruction for one regeneration. If it is relevant,
return is_relevant=true.
"""
    return _generate_gemini_response(
        prompt,
        ImageContentValidation,
        image_bytes,
    )


async def generate_learning_moment(user_id, analysis_id: str, post_text: str, item: dict) -> None:
    try:
        record_id = ObjectId(analysis_id)
    except (InvalidId, TypeError):
        return

    stage = "educational_content"
    learning_content = None
    try:
        content = await asyncio.to_thread(generate_educational_content, post_text, item)
        learning_content = content.model_dump()
        stage = "scene"
        visual_scene_description = await asyncio.to_thread(
            generate_visual_scene_description,
            post_text,
            item,
            learning_content,
        )
        learning_content["visual_scene_description"] = visual_scene_description
        _update_learning_moment(record_id, user_id, {
            "status": "generating_image",
            "title": learning_content["title"],
            "explanation": learning_content["educational_explanation"],
            "takeaway": learning_content["takeaway"],
            "manipulationTechnique": learning_content["manipulation_technique"],
            "visualSceneDescription": learning_content["visual_scene_description"],
            "chalkboardContent": learning_content["chalkboard_content"],
        })

        stage = "image_generation"
        image_bytes = await asyncio.to_thread(
            generate_cartoon,
            learning_content,
            post_text,
            item,
        )
        stage = "image_validation"
        validation = await asyncio.to_thread(
            validate_generated_image,
            image_bytes,
            post_text,
            item,
            learning_content,
        )
        if not validation.is_relevant:
            correction = validation.reason or (
                "The main activity or objects did not depict the supplied lesson."
            )
            stage = "image_generation"
            image_bytes = await asyncio.to_thread(
                generate_cartoon,
                learning_content,
                post_text,
                item,
                correction,
            )
            stage = "image_validation"
            validation = await asyncio.to_thread(
                validate_generated_image,
                image_bytes,
                post_text,
                item,
                learning_content,
            )
            if not validation.is_relevant:
                raise ImageRelevanceError(
                    "The generated image remained unrelated after one correction."
                )

        image_extension = ".png" if image_bytes.startswith(b"\x89PNG\r\n\x1a\n") else (
            ".jpg" if image_bytes.startswith(b"\xff\xd8\xff") else ".webp"
        )
        image_path = IMAGE_DIR / f"{record_id}{image_extension}"
        await asyncio.to_thread(image_path.write_bytes, image_bytes)

        _update_learning_moment(record_id, user_id, {
            "status": "completed",
            "title": learning_content["title"],
            "explanation": learning_content["educational_explanation"],
            "takeaway": learning_content["takeaway"],
            "manipulationTechnique": learning_content["manipulation_technique"],
            "visualSceneDescription": learning_content["visual_scene_description"],
            "chalkboardContent": learning_content["chalkboard_content"],
            "imageReference": f"/learning-moment-images/{record_id}{image_extension}",
        })
    except Exception as exc:
        logger.exception("Learning Moment generation failed for analysis %s", record_id)
        error = str(exc)
        if isinstance(exc, ImageRelevanceError):
            error = "The cartoon did not match the lesson after one retry. Please try again later."
        elif "GEMINI_API_KEY not found" in error:
            error = "Add GEMINI_API_KEY to backend/.env, then restart the backend."
        elif isinstance(exc, CloudflareWorkersAIError) and exc.quota_exhausted:
            error = "Cloudflare Workers AI free usage is exhausted or rate-limited. Try again after the limit resets."
        elif "CLOUDFLARE_ACCOUNT_ID" in error or "CLOUDFLARE_API_TOKEN" in error:
            error = "Add CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN to backend/.env, then restart the backend."
        elif isinstance(exc, CloudflareWorkersAIError) and exc.status_code in (401, 403):
            error = "Cloudflare rejected the credentials. Check the account ID and Workers AI token permissions."
        elif isinstance(exc, CloudflareWorkersAIError):
            error = "Cloudflare Workers AI could not generate the cartoon. Check the backend log for details."
        elif stage == "scene":
            error = "A lesson-specific cartoon scene could not be prepared. Please retry the Learning Moment."
        elif stage == "image_validation":
            error = "The cartoon could not be checked against the lesson. Please retry the Learning Moment."
        elif stage == "image_generation":
            error = "The cartoon could not be generated. Check Cloudflare configuration and the backend log."
        else:
            error = "Educational content could not be generated. Check the backend log for details."
        _update_learning_moment(record_id, user_id, {
            "status": "failed",
            "error": error,
            **({
                "title": learning_content["title"],
                "explanation": learning_content["educational_explanation"],
                "takeaway": learning_content["takeaway"],
                "manipulationTechnique": learning_content["manipulation_technique"],
                "visualSceneDescription": learning_content.get("visual_scene_description"),
                "chalkboardContent": learning_content["chalkboard_content"],
            } if learning_content else {}),
        })


@router.get("/{analysis_id}")
def get_learning_moment(analysis_id: str, user=Depends(get_current_user)):
    try:
        record_id = ObjectId(analysis_id)
    except InvalidId:
        raise HTTPException(status_code=404, detail="Analysis record not found.")

    record = get_database().analyses.find_one({
        "_id": record_id,
        "userId": user["_id"],
    })
    if not record:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    return record.get("learningMoment", {"status": "not_requested"})


@router.post("/{analysis_id}/retry")
def retry_learning_moment(
    analysis_id: str,
    background_tasks: BackgroundTasks,
    user=Depends(get_current_user),
):
    try:
        record_id = ObjectId(analysis_id)
    except InvalidId as exc:
        raise HTTPException(status_code=404, detail="Analysis record not found.") from exc

    collection = get_database().analyses
    record = collection.find_one({
        "_id": record_id,
        "userId": user["_id"],
    })
    if not record:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    if record.get("source") != "manual":
        raise HTTPException(status_code=409, detail="Learning Moments are only available for pasted posts.")

    moment = record.get("learningMoment", {})
    if moment.get("status") == "completed":
        return moment
    if moment.get("status") in ("generating", "generating_image"):
        return moment
    if moment.get("status") not in ("failed", "not_requested"):
        raise HTTPException(status_code=409, detail="This Learning Moment cannot be retried.")

    collection.update_one(
        {"_id": record_id, "userId": user["_id"]},
        {"$set": {"learningMoment": {"status": "generating"}}},
    )
    background_tasks.add_task(
        generate_learning_moment,
        user["_id"],
        str(record_id),
        record.get("postText", ""),
        {
            "analysis": record.get("analysis", {}),
            "evidence_links": record.get("evidenceLinks", []),
        },
    )
    return {"status": "generating"}
