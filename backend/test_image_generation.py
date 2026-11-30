import base64
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))

import image_generation


class ImageGenerationTests(unittest.TestCase):
    def test_cloudflare_request_uses_topic_context_without_reference_image(self):
        image_bytes = b"\x89PNG\r\n\x1a\nexample"
        response = unittest.mock.Mock()
        response.status_code = 200
        response.json.return_value = {
            "success": True,
            "result": {"image": base64.b64encode(image_bytes).decode("ascii")},
        }
        content = {
            "title": "How Blood Is Filtered",
            "educational_explanation": "The liver and kidneys filter blood; detox tea is not proven to scrub it clean.",
            "takeaway": "A complete-cleansing claim needs clinical evidence.",
            "manipulation_technique": "Sensationalism",
            "visual_scene_description": "The professor points to liver and kidney diagrams filtering a blood-flow model while the student questions a detox-tea bottle.",
            "chalkboard_content": ["Liver", "Kidneys", "Blood filtration"],
        }
        item = {
            "analysis": {
                "extracted_claim": "A detox tea removes all contaminants from blood.",
                "verdict": "Misleading",
                "explanation": "The claim lacks clinical evidence.",
                "manipulation_techniques": ["Sensationalism"],
            },
        }

        with patch.dict(os.environ, {
            "CLOUDFLARE_ACCOUNT_ID": "account-test",
            "CLOUDFLARE_API_TOKEN": "token-test",
        }), patch("image_generation.httpx.post", return_value=response) as post:
            result = image_generation.generate_cartoon(
                content,
                "The submitted post claims detox tea filters blood.",
                item,
            )

        self.assertEqual(result, image_bytes)
        args, kwargs = post.call_args
        self.assertIn("account-test", args[0])
        self.assertIn(image_generation.MODEL_ID, args[0])
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer token-test")
        self.assertEqual(kwargs["files"]["width"], (None, "1536"))
        self.assertEqual(kwargs["files"]["height"], (None, "864"))
        self.assertNotIn("input_image_0", kwargs["files"])
        prompt = kwargs["files"]["prompt"][1]
        self.assertIn("The submitted post claims detox tea filters blood.", prompt)
        self.assertIn("How Blood Is Filtered", prompt)
        self.assertIn("The liver and kidneys filter blood", prompt)
        self.assertIn("A complete-cleansing claim needs clinical evidence.", prompt)
        self.assertIn("Sensationalism", prompt)
        self.assertIn("Blood filtration", prompt)
        self.assertIn("no stock-market charts", prompt)

    def test_prompts_stay_specific_for_health_finance_and_causality(self):
        examples = [
            {
                "topic": "health",
                "post": "A detox tea removes all synthetic particles from the bloodstream.",
                "content": {
                    "title": "How Blood Is Filtered",
                    "educational_explanation": "The liver and kidneys filter blood; tea is not proven to scrub it clean.",
                    "takeaway": "Complete-cleansing claims need clinical evidence.",
                    "manipulation_technique": "Sensationalism",
                    "visual_scene_description": "The professor explains liver and kidney filtration using a blood-flow model and questions a detox-tea bottle.",
                    "chalkboard_content": ["Liver", "Kidneys", "Blood filtration"],
                },
                "expected": ("Blood filtration", "no stock-market charts"),
                "forbidden": ("45% Monthly Returns", "Trading terminal"),
            },
            {
                "topic": "finance",
                "post": "An investment guarantees 45% monthly returns with no risk.",
                "content": {
                    "title": "Guaranteed Returns Need Evidence",
                    "educational_explanation": "A guaranteed high return without risk is not supported by the post's evidence.",
                    "takeaway": "Check risk and full performance records.",
                    "manipulation_technique": "False certainty",
                    "visual_scene_description": "The professor compares a promise of high returns with a complete record showing risk, while the student questions the guarantee.",
                    "chalkboard_content": ["Claimed return", "Risk", "Full record"],
                },
                "expected": ("Claimed return", "no blood, organs"),
                "forbidden": ("Blood filtration", "Kidneys"),
            },
            {
                "topic": "causality",
                "post": "Ice-cream sales and swimming incidents rise together, so one causes the other.",
                "content": {
                    "title": "Correlation Is Not Causation",
                    "educational_explanation": "Two trends moving together do not establish that one causes the other.",
                    "takeaway": "Look for a causal mechanism and rule out common causes.",
                    "manipulation_technique": "False cause",
                    "visual_scene_description": "The professor points to two parallel rising trend lines and a shared seasonal sun, showing the student a possible common cause.",
                    "chalkboard_content": ["Correlation", "Common cause", "Causation?"],
                },
                "expected": ("Correlation Is Not Causation", "Exclude finance and health imagery"),
                "forbidden": ("45% monthly returns", "Detox tea"),
            },
        ]
        for example in examples:
            with self.subTest(topic=example["topic"]):
                prompt = image_generation.build_image_prompt(
                    example["content"],
                    example["post"],
                    {"analysis": {"extracted_claim": example["post"]}},
                )
                self.assertIn(example["content"]["title"], prompt)
                self.assertIn(example["content"]["educational_explanation"], prompt)
                self.assertIn(example["content"]["takeaway"], prompt)
                self.assertIn(example["content"]["manipulation_technique"], prompt)
                self.assertIn(example["content"]["visual_scene_description"], prompt)
                self.assertIn(example["expected"][0], prompt)
                self.assertIn(example["expected"][1], prompt)
                for forbidden in example["forbidden"]:
                    self.assertNotIn(forbidden, prompt)

    def test_free_quota_errors_are_classified_without_paid_fallback(self):
        error = image_generation._response_error(
            400,
            {"errors": [{"message": "Daily free neuron limit exceeded"}]},
        )

        self.assertTrue(error.quota_exhausted)
        self.assertEqual(error.status_code, 400)

    def test_missing_cloudflare_credentials_fail_before_request(self):
        clean_env = {
            key: value
            for key, value in os.environ.items()
            if key not in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")
        }

        with patch.dict(os.environ, clean_env, clear=True), patch(
            "image_generation.httpx.post"
        ) as post:
            with self.assertRaisesRegex(RuntimeError, "CLOUDFLARE_ACCOUNT_ID"):
                image_generation.generate_cartoon({}, "post", {})
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
