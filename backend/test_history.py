import sys
import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from bson import ObjectId
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))

import history


class FakeCursor:
    def __init__(self, documents):
        self.documents = documents

    def sort(self, field, direction):
        self.documents.sort(key=lambda document: document.get(field), reverse=direction < 0)
        return self

    def skip(self, count):
        self.documents = self.documents[count:]
        return self

    def limit(self, count):
        self.documents = self.documents[:count]
        return self

    def __iter__(self):
        return iter(self.documents)


class FakeCollection:
    def __init__(self):
        self.documents = []

    def update_one(self, query, update, upsert=False):
        for document in self.documents:
            if all(document.get(key) == value for key, value in query.items()):
                return
        if upsert:
            document = deepcopy(update["$setOnInsert"])
            document["_id"] = ObjectId()
            self.documents.append(document)

    def find(self, query, projection=None):
        documents = [
            deepcopy(document)
            for document in self.documents
            if all(document.get(key) == value for key, value in query.items())
        ]
        return FakeCursor(documents)

    def find_one(self, query):
        for document in self.documents:
            if all(document.get(key) == value for key, value in query.items()):
                return deepcopy(document)
        return None


class FakeDatabase:
    def __init__(self):
        self.analyses = FakeCollection()


class AnalysisHistoryTests(unittest.TestCase):
    def setUp(self):
        self.database = FakeDatabase()
        self.database_patch = patch("history.get_database", return_value=self.database)
        self.database_patch.start()
        self.addCleanup(self.database_patch.stop)
        self.user_id = ObjectId()

    def test_persists_pipeline_result_and_upserts_by_run_and_post(self):
        result = {
            "eligible_posts": [{
                "text": "Original Bluesky post",
                "analysis": {
                    "domain": "Science",
                    "extracted_claim": "The claim",
                    "manipulation_techniques": ["False Certainty"],
                    "verdict": "Unverified",
                    "explanation": "Evidence is limited.",
                    "highlighted_phrases": ["proven instantly"],
                },
                "evidence_links": [{
                    "title": "Source title",
                    "source": "PubMed",
                    "url": "https://example.test/source",
                }],
            }],
        }
        run_id = uuid4()
        source_posts = [{
            "text": "Original Bluesky post",
            "id": "at://did:plc:author/app.bsky.feed.post/abc",
            "created_at": "2026-11-30T10:00:00Z",
            "author": "author.bsky.social",
        }]

        self.assertTrue(history.persist_analysis_results(
            self.user_id,
            result,
            "bluesky",
            source_posts=source_posts,
            analysis_run_id=run_id,
        ))
        self.assertTrue(history.persist_analysis_results(
            self.user_id,
            result,
            "bluesky",
            source_posts=source_posts,
            analysis_run_id=run_id,
        ))

        self.assertEqual(len(self.database.analyses.documents), 1)
        stored = self.database.analyses.documents[0]
        self.assertEqual(stored["userId"], self.user_id)
        self.assertEqual(stored["postText"], "Original Bluesky post")
        self.assertEqual(stored["postId"], source_posts[0]["id"])
        self.assertEqual(stored["author"], "author.bsky.social")
        self.assertEqual(stored["originalPostedAt"], source_posts[0]["created_at"])
        self.assertEqual(stored["analysis"], result["eligible_posts"][0]["analysis"])
        self.assertEqual(stored["evidenceLinks"], result["eligible_posts"][0]["evidence_links"])
        self.assertEqual(stored["highlightedPhrases"], ["proven instantly"])
        self.assertNotIn("postUrl", stored)
        self.assertNotIn("supportingEvidence", stored)

    def test_manual_posts_do_not_persist_placeholder_author_or_missing_metadata(self):
        result = {
            "eligible_posts": [{
                "text": "Pasted post",
                "author": "Demo Feed",
                "analysis": {"domain": "Finance", "verdict": "Supported"},
                "evidence_links": [],
            }],
        }

        history.persist_analysis_results(
            self.user_id,
            result,
            "manual",
            source_posts=[{"text": "Pasted post", "author": "Demo Feed"}],
            analysis_run_id=uuid4(),
        )

        stored = self.database.analyses.documents[0]
        self.assertNotIn("author", stored)
        self.assertNotIn("postId", stored)
        self.assertNotIn("originalPostedAt", stored)

    def test_list_and_detail_are_scoped_to_authenticated_user(self):
        other_user_id = ObjectId()
        for owner_id, text in ((self.user_id, "My analysis"), (other_user_id, "Other analysis")):
            self.database.analyses.documents.append({
                "_id": ObjectId(),
                "userId": owner_id,
                "postText": text,
                "analyzedAt": datetime(2026, 11, 30),
                "domain": "Science",
                "analysis": {
                    "verdict": "Supported",
                    "manipulation_techniques": [],
                    "explanation": "Saved explanation.",
                },
                "evidenceLinks": [],
            })
        self.database.analyses.documents.append({
            "_id": ObjectId(),
            "userId": self.user_id,
            "postText": "Newer analysis",
            "analyzedAt": datetime(2026, 11, 30, 1),
            "domain": "Finance",
            "analysis": {"verdict": "Unverified", "manipulation_techniques": []},
            "evidenceLinks": [],
        })

        app = FastAPI()
        app.include_router(history.router)
        app.dependency_overrides[history.get_current_user] = lambda: {"_id": self.user_id}
        client = TestClient(app)
        own_id = str(self.database.analyses.documents[0]["_id"])
        other_id = str(self.database.analyses.documents[1]["_id"])

        listing = client.get("/api/history")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(
            [item["postText"] for item in listing.json()["items"]],
            ["Newer analysis", "My analysis"],
        )
        self.assertEqual(
            listing.json()["items"][0]["analyzedAt"],
            "2026-11-30T01:00:00+00:00",
        )
        self.assertEqual(
            client.get(f"/api/history/{own_id}").json()["analyzedAt"],
            "2026-11-30T00:00:00+00:00",
        )
        self.assertEqual(
            client.get(f"/api/history/{own_id}").json()["analysis"]["explanation"],
            "Saved explanation.",
        )
        self.assertEqual(client.get(f"/api/history/{other_id}").status_code, 404)

    def test_database_failure_does_not_raise_to_analysis_caller(self):
        with patch("history.get_database", side_effect=HTTPException(status_code=503)):
            with self.assertLogs("history", level="ERROR"):
                saved = history.persist_analysis_results(
                    self.user_id,
                    {"eligible_posts": [{
                        "text": "Post",
                        "analysis": {"domain": "Science"},
                        "evidence_links": [],
                    }]},
                    "manual",
                    analysis_run_id=uuid4(),
                )
        self.assertFalse(saved)


if __name__ == "__main__":
    unittest.main()
