import hashlib
import logging
from collections import defaultdict, deque
from datetime import datetime, timezone
from uuid import uuid4

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from auth import get_current_user
from database import get_database


router = APIRouter(prefix="/api/history", tags=["analysis history"])
logger = logging.getLogger(__name__)


def _as_utc_datetime(value):
    # PyMongo returns BSON dates as naive UTC datetimes by default.
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def persist_analysis_results(
    user_id,
    result,
    source,
    source_posts=None,
    analysis_run_id=None,
):
    eligible_posts = result.get("eligible_posts", [])
    if not eligible_posts:
        return True

    analysis_run_id = str(analysis_run_id or uuid4())
    analyzed_at = datetime.now(timezone.utc)
    metadata_by_text = defaultdict(deque)
    for post in source_posts or []:
        if post.get("text") is not None:
            metadata_by_text[post["text"]].append(post)

    records = []
    for index, item in enumerate(eligible_posts):
        analysis = item["analysis"]
        metadata_queue = metadata_by_text.get(item["text"])
        post_metadata = metadata_queue.popleft() if metadata_queue else {}
        post_id = post_metadata.get("id")
        post_key = post_id or hashlib.sha256(item["text"].encode("utf-8")).hexdigest()
        record = {
            "userId": user_id,
            "analysisRunId": analysis_run_id,
            "postKey": f"{index}:{post_key}",
            "source": source,
            "postText": item["text"],
            "analyzedAt": analyzed_at,
            "domain": analysis.get("domain"),
            "analysis": analysis,
            "evidenceLinks": item.get("evidence_links", []),
            "learningMoment": {
                "status": "generating" if source == "manual" else "not_requested",
            },
        }

        if post_id:
            record["postId"] = post_id
        if source == "bluesky" and post_metadata.get("author"):
            record["author"] = post_metadata["author"]
        if source == "bluesky" and post_metadata.get("created_at"):
            record["originalPostedAt"] = post_metadata["created_at"]
        if post_metadata.get("post_url"):
            record["postUrl"] = post_metadata["post_url"]

        optional_analysis_fields = {
            "highlightedPhrases": "highlighted_phrases",
            "supportingEvidence": "supporting_evidence",
            "contradictingEvidence": "contradicting_evidence",
        }
        for stored_field, analysis_field in optional_analysis_fields.items():
            if analysis_field in analysis:
                record[stored_field] = analysis[analysis_field]

        records.append(record)

    try:
        collection = get_database().analyses
        for record, item in zip(records, eligible_posts):
            collection.update_one(
                {
                    "userId": user_id,
                    "analysisRunId": analysis_run_id,
                    "postKey": record["postKey"],
                },
                {"$setOnInsert": record},
                upsert=True,
            )
            saved_record = collection.find_one({
                "userId": user_id,
                "analysisRunId": analysis_run_id,
                "postKey": record["postKey"],
            })
            if saved_record:
                item["analysisId"] = str(saved_record["_id"])
                item["learningMoment"] = saved_record.get("learningMoment", {
                    "status": "generating" if source == "manual" else "not_requested",
                })
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
        logger.exception("Could not save analysis history for user %s", user_id)
        return False
    except PyMongoError:
        logger.exception("Could not save analysis history for user %s", user_id)
        return False

    return True


def _serialize_record(record):
    serialized = {key: value for key, value in record.items() if key != "userId"}
    serialized["id"] = str(serialized.pop("_id"))
    serialized.pop("analysisRunId", None)
    serialized.pop("postKey", None)
    if "analyzedAt" in serialized:
        serialized["analyzedAt"] = _as_utc_datetime(serialized["analyzedAt"])
    return serialized


def _history_summary(record):
    analysis = record.get("analysis", {})
    return {
        "id": str(record["_id"]),
        "postText": record["postText"],
        "author": record.get("author"),
        "analyzedAt": _as_utc_datetime(record["analyzedAt"]),
        "domain": record.get("domain"),
        "verdict": analysis.get("verdict"),
        "manipulationTechniques": analysis.get("manipulation_techniques", []),
    }


@router.get("")
def list_history(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user=Depends(get_current_user),
):
    records = list(
        get_database().analyses.find(
            {"userId": user["_id"]},
            {
                "postText": 1,
                "author": 1,
                "analyzedAt": 1,
                "domain": 1,
                "analysis.verdict": 1,
                "analysis.manipulation_techniques": 1,
            },
        )
        .sort("analyzedAt", DESCENDING)
        .skip(offset)
        .limit(limit + 1)
    )
    has_more = len(records) > limit
    return {
        "items": [_history_summary(record) for record in records[:limit]],
        "hasMore": has_more,
    }


@router.get("/{analysis_id}")
def get_history_record(analysis_id: str, user=Depends(get_current_user)):
    try:
        record_id = ObjectId(analysis_id)
    except InvalidId as exc:
        raise HTTPException(status_code=404, detail="Analysis record not found.") from exc

    record = get_database().analyses.find_one({
        "_id": record_id,
        "userId": user["_id"],
    })
    if not record:
        raise HTTPException(status_code=404, detail="Analysis record not found.")
    return _serialize_record(record)
