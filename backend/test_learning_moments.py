import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bson import ObjectId

sys.path.insert(0, str(Path(__file__).parent))

import learning_moments


class FakeCollection:
    def __init__(self):
        self.updates = []

    def update_one(self, query, update):
        self.updates.append((query, update))


class FakeDatabase:
    def __init__(self):
        self.analyses = FakeCollection()


class LearningMomentTests(unittest.TestCase):
    def test_scene_prompt_uses_all_generated_lesson_details(self):
        content = {
            "title": "How Blood Is Filtered",
            "educational_explanation": "The liver and kidneys filter blood naturally.",
            "takeaway": "A tea cannot be assumed to scrub the bloodstream clean.",
            "manipulation_technique": "Sensationalism",
            "chalkboard_content": ["Liver", "Kidneys", "Blood filtration"],
        }
        item = {
            "analysis": {
                "extracted_claim": "Detox tea removes all contaminants.",
                "explanation": "There is no clinical evidence for the claim.",
            },
        }
        scene = learning_moments.LearningMomentScene(
            visual_scene_description=(
                "The professor demonstrates liver and kidney filtration with a "
                "blood-flow model while the student questions a tea bottle."
            ),
        )

        with patch(
            "learning_moments._generate_gemini_response",
            return_value=scene,
        ) as generate:
            result = learning_moments.generate_visual_scene_description(
                "A detox tea removes all contaminants.",
                item,
                content,
            )

        self.assertEqual(result, scene.visual_scene_description)
        prompt = generate.call_args.args[0]
        for expected in (
            content["title"],
            content["educational_explanation"],
            content["takeaway"],
            content["manipulation_technique"],
            "Blood filtration",
            item["analysis"]["explanation"],
        ):
            self.assertIn(expected, prompt)
        self.assertIs(generate.call_args.args[1], learning_moments.LearningMomentScene)

    def test_image_validator_receives_generated_image_and_expected_lesson(self):
        content = {
            "title": "Correlation Is Not Causation",
            "educational_explanation": "Two trends moving together do not prove causation.",
            "takeaway": "Check for a causal mechanism.",
            "manipulation_technique": "False cause",
            "visual_scene_description": "Two parallel trends with a shared seasonal factor.",
            "chalkboard_content": ["Correlation", "Common cause"],
        }
        validation = learning_moments.ImageContentValidation(
            is_relevant=False,
            reason="The image contains unrelated investment charts.",
        )
        image_bytes = b"\x89PNG\r\n\x1a\nimage"

        with patch(
            "learning_moments._generate_gemini_response",
            return_value=validation,
        ) as generate:
            result = learning_moments.validate_generated_image(
                image_bytes,
                "Two events rise together.",
                {"analysis": {"extracted_claim": "One event causes the other."}},
                content,
            )

        self.assertFalse(result.is_relevant)
        self.assertEqual(generate.call_args.args[2], image_bytes)
        prompt = generate.call_args.args[0]
        self.assertIn(content["title"], prompt)
        self.assertIn(content["educational_explanation"], prompt)
        self.assertIn(content["takeaway"], prompt)
        self.assertIn("Common cause", prompt)

    def test_unrelated_image_is_regenerated_once_before_saving(self):
        database = FakeDatabase()
        analysis_id = str(ObjectId())
        content = learning_moments.LearningMomentContent(
            title="How Blood Is Filtered",
            educational_explanation="The liver and kidneys filter blood naturally.",
            takeaway="Detox claims need evidence.",
            manipulation_technique="Sensationalism",
            visual_scene_description="Professor teaching in a classroom.",
            chalkboard_content=["Liver", "Kidneys", "Blood filtration"],
        )
        first_image = b"\xff\xd8\xfffirst-image"
        corrected_image = b"\xff\xd8\xffcorrected-image"
        validations = [
            learning_moments.ImageContentValidation(
                is_relevant=False,
                reason="The image shows stock-market charts instead of blood filtration.",
            ),
            learning_moments.ImageContentValidation(
                is_relevant=True,
                reason="The image depicts blood filtration.",
            ),
        ]

        with tempfile.TemporaryDirectory() as temporary_directory:
            with (
                patch("learning_moments.get_database", return_value=database),
                patch("learning_moments.IMAGE_DIR", Path(temporary_directory)),
                patch("learning_moments.generate_educational_content", return_value=content),
                patch(
                    "learning_moments.generate_visual_scene_description",
                    return_value="The professor points to liver and kidney filtration diagrams.",
                ),
                patch(
                    "learning_moments.generate_cartoon",
                    side_effect=[first_image, corrected_image],
                ) as generate,
                patch(
                    "learning_moments.validate_generated_image",
                    side_effect=validations,
                ) as validate,
            ):
                import asyncio

                asyncio.run(learning_moments.generate_learning_moment(
                    ObjectId(),
                    analysis_id,
                    "A detox tea removes all contaminants from blood.",
                    {"analysis": {"extracted_claim": "A detox tea cleans blood."}},
                ))

            self.assertEqual(generate.call_count, 2)
            self.assertIn("stock-market charts", generate.call_args.args[3])
            self.assertEqual(validate.call_count, 2)
            self.assertEqual(
                database.analyses.updates[-1][1]["$set"]["learningMoment"]["status"],
                "completed",
            )
            saved_images = list(Path(temporary_directory).iterdir())
            self.assertEqual(len(saved_images), 1)
            self.assertEqual(saved_images[0].read_bytes(), corrected_image)

    def test_still_unrelated_after_one_retry_is_saved_as_failure(self):
        database = FakeDatabase()
        analysis_id = str(ObjectId())
        content = learning_moments.LearningMomentContent(
            title="How Blood Is Filtered",
            educational_explanation="The liver and kidneys filter blood naturally.",
            takeaway="Detox claims need evidence.",
            manipulation_technique="Sensationalism",
            visual_scene_description="Professor teaching in a classroom.",
            chalkboard_content=["Liver", "Kidneys", "Blood filtration"],
        )
        image_bytes = b"\xff\xd8\xffunrelated-image"
        unrelated = learning_moments.ImageContentValidation(
            is_relevant=False,
            reason="The picture focuses on an unrelated topic.",
        )

        with tempfile.TemporaryDirectory() as temporary_directory:
            with (
                patch("learning_moments.get_database", return_value=database),
                patch("learning_moments.IMAGE_DIR", Path(temporary_directory)),
                patch("learning_moments.generate_educational_content", return_value=content),
                patch(
                    "learning_moments.generate_visual_scene_description",
                    return_value="The professor shows blood filtration.",
                ),
                patch(
                    "learning_moments.generate_cartoon",
                    return_value=image_bytes,
                ) as generate,
                patch(
                    "learning_moments.validate_generated_image",
                    side_effect=[unrelated, unrelated],
                ),
            ):
                import asyncio

                asyncio.run(learning_moments.generate_learning_moment(
                    ObjectId(),
                    analysis_id,
                    "A detox tea removes contaminants from blood.",
                    {"analysis": {"extracted_claim": "A detox tea cleans blood."}},
                ))

            self.assertEqual(generate.call_count, 2)
            final_moment = database.analyses.updates[-1][1]["$set"]["learningMoment"]
            self.assertEqual(final_moment["status"], "failed")
            self.assertIn("did not match the lesson", final_moment["error"])
            self.assertEqual(list(Path(temporary_directory).iterdir()), [])

    def test_validation_service_failure_fails_gracefully_without_saving_image(self):
        database = FakeDatabase()
        analysis_id = str(ObjectId())
        content = learning_moments.LearningMomentContent(
            title="How Blood Is Filtered",
            educational_explanation="The liver and kidneys filter blood naturally.",
            takeaway="Detox claims need evidence.",
            manipulation_technique="Sensationalism",
            visual_scene_description="Professor teaching in a classroom.",
            chalkboard_content=["Liver", "Kidneys", "Blood filtration"],
        )

        with tempfile.TemporaryDirectory() as temporary_directory:
            with (
                patch("learning_moments.get_database", return_value=database),
                patch("learning_moments.IMAGE_DIR", Path(temporary_directory)),
                patch("learning_moments.generate_educational_content", return_value=content),
                patch(
                    "learning_moments.generate_visual_scene_description",
                    return_value="The professor shows blood filtration.",
                ),
                patch(
                    "learning_moments.generate_cartoon",
                    return_value=b"\xff\xd8\xffimage",
                ),
                patch(
                    "learning_moments.validate_generated_image",
                    side_effect=RuntimeError("Vision service unavailable."),
                ),
            ):
                import asyncio

                with self.assertLogs("learning_moments", level="ERROR"):
                    asyncio.run(learning_moments.generate_learning_moment(
                        ObjectId(),
                        analysis_id,
                        "A detox tea removes contaminants from blood.",
                        {"analysis": {"extracted_claim": "A detox tea cleans blood."}},
                    ))

            final_moment = database.analyses.updates[-1][1]["$set"]["learningMoment"]
            self.assertEqual(final_moment["status"], "failed")
            self.assertIn("could not be checked", final_moment["error"])
            self.assertEqual(list(Path(temporary_directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
