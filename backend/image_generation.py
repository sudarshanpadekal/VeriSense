import base64
import json
import os

import httpx


MODEL_ID = "@cf/black-forest-labs/flux-2-klein-4b"
IMAGE_API_URL = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model_id}"


class CloudflareWorkersAIError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None, quota_exhausted: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.quota_exhausted = quota_exhausted


def _topic_category(content: dict, post_text: str) -> str:
    text = " ".join((
        post_text,
        content.get("title", ""),
        content.get("educational_explanation", ""),
        content.get("takeaway", ""),
        content.get("visual_scene_description", ""),
    )).lower()
    finance_terms = (
        "investment", "stock market", "stock", "trading", "monthly return",
        "returns", "portfolio", "financial", "profit",
    )
    health_terms = (
        "blood", "liver", "kidney", "detox", "tea", "supplement",
        "circulatory", "filtration", "health",
    )
    causality_terms = (
        "correlation", "causation", "causal", "causality", "associated with",
    )
    finance_count = sum(term in text for term in finance_terms)
    health_count = sum(term in text for term in health_terms)
    causality_count = sum(term in text for term in causality_terms)
    if finance_count > health_count and finance_count >= causality_count:
        return "finance"
    if health_count > finance_count and health_count >= causality_count:
        return "health"
    if causality_count:
        return "causality"
    return "general"


def topic_specific_guidance(content: dict, post_text: str) -> str:
    category = _topic_category(content, post_text)
    if category == "health":
        text = f"{post_text} {content.get('educational_explanation', '')}".lower()
        if not any(term in text for term in ("detox", "tea", "blood", "liver", "kidney")):
            return (
                "Show only the specific health mechanism and misleading claim "
                "described in the post and lesson; do not assume this is a detox "
                "or blood-filtration topic."
            )
        return (
            "Make blood filtration the central visual: the professor demonstrates "
            "the liver and kidneys filtering a blood-flow model. Include a detox-tea "
            "bottle or advertisement as the questioned claim, and the student's "
            "skeptical question. Use only health-related props."
        )
    if category == "finance":
        text = f"{post_text} {content.get('educational_explanation', '')}".lower()
        if not any(term in text for term in ("guarantee", "risk-free", "monthly return")):
            return (
                "Use only the financial instrument, claim, and evidence described "
                "in the post and lesson; do not invent amounts or outcomes."
            )
        return (
            "Make the financial claim unmistakable: show the post's promised "
            "investment return as an advertisement under scrutiny, alongside a "
            "risk/full-record comparison. The professor questions the guarantee "
            "and the student challenges it. Do not invent amounts or outcomes."
        )
    if category == "causality":
        return (
            "Show the specific variables from the post as separate trends that "
            "move together, without an arrow claiming that one causes the other. "
            "The professor explains that a shared factor could influence both; "
            "the student asks what evidence would establish causation. Do not add "
            "numbers or assert an unverified cause."
        )
    return (
        "Identify the main concept from the supplied lesson and build the scene "
        "around concrete objects and actions that explain only that concept."
    )


def build_image_prompt(
    content: dict,
    post_text: str,
    item: dict,
    correction_instruction: str | None = None,
) -> str:
    analysis = item.get("analysis", {})
    chalkboard = "; ".join(content.get("chalkboard_content", []))
    techniques = content.get("manipulation_technique", "None detected")
    category = _topic_category(content, post_text)
    topic_exclusions = {
        "health": (
            "Exclude financial subject matter completely: no stock-market charts, "
            "trading, investments, portfolios, returns, or finance terminology."
        ),
        "finance": (
            "Exclude medical and detox subject matter completely: no blood, organs, "
            "liver or kidney diagrams, tea bottles, or medical equipment."
        ),
        "causality": (
            "Exclude finance and health imagery; use only objects needed to explain "
            "the specific variables and the difference between correlation and causation."
        ),
        "general": (
            "Exclude unrelated financial, medical, scientific, or other domain props "
            "unless they are explicitly part of this lesson."
        ),
    }[category]
    correction = (correction_instruction or "").strip()[:500]
    return f"""
Create one high-quality landscape 16:9 educational cartoon. Use a warm, detailed
3D storybook illustration style, rich colors, appealing golden classroom light,
expressive faces, and natural interaction. This is a new image, not an edit or
continuation of another illustration.

Keep recurring character designs consistent from image to image:
- A friendly elderly professor with fluffy white hair, a full white beard, round
  spectacles, a cream/brown tweed jacket, kind expressive eyes, and theatrical
  teaching gestures.
- The same curious young girl student with dark chestnut hair in a high bun with
  soft bangs, a mustard-yellow sweater, and large expressive eyes.
- Keep the professor on the left and the student on the right, with a chalkboard
  behind them and classroom table props in the foreground.

The educational subject is {category}. The central action and important objects
must clearly teach this exact lesson; a professor and student alone are not
sufficient. Show the professor actively demonstrating the concept, and the
student reacting to or questioning the claim. Show the questionable claim as
under examination, not as proven fact. Use the supplied scene description as
the visual plan:
{content.get("visual_scene_description", "")}

Topic-specific visual focus:
{topic_specific_guidance(content, post_text)}

Original post:
{post_text}

Extracted claim:
{analysis.get("extracted_claim", "Not available")}

Learning Moment title:
{content.get("title", "")}

Learning Moment lesson:
{content.get("educational_explanation", "")}

Takeaway:
{content.get("takeaway", "")}

Learning Moment manipulation technique:
{techniques}

Existing credibility verdict:
{analysis.get("verdict", "Not available")}

Existing analysis explanation:
{analysis.get("explanation", "Not available")}

Chalkboard content must use only these short, accurate labels:
{chalkboard or "Use a short relevant heading only"}

{topic_exclusions}
Do not introduce any object, chart, number, label, or activity that is not
relevant to the post, lesson, or scene description. Never reuse subject matter
from a style/reference image; no reference image is supplied. Do not invent
scientific findings, financial statistics, evidence, or text. Prioritize a clear
visual explanation over attempting long or tiny lettering.
{f"Correction for this regeneration: {correction}. Correct that mismatch while preserving the same characters, classroom style, and topic-specific lesson." if correction else ""}
"""


def _image_extension(image_bytes: bytes) -> str:
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if len(image_bytes) >= 12 and image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return ".webp"
    raise CloudflareWorkersAIError("Cloudflare Workers AI returned an unsupported image format.")


def _response_error(status_code: int, data: dict | None) -> CloudflareWorkersAIError:
    messages = json.dumps((data or {}).get("errors", []), ensure_ascii=False).lower()
    quota_exhausted = status_code == 429 or any(
        phrase in messages
        for phrase in ("quota", "daily limit", "daily free", "free allocation", "neuron", "rate limit")
    )
    if quota_exhausted:
        return CloudflareWorkersAIError(
            "Cloudflare Workers AI free usage limit reached.",
            status_code=status_code,
            quota_exhausted=True,
        )
    return CloudflareWorkersAIError(
        "Cloudflare Workers AI image request failed.",
        status_code=status_code,
    )


def generate_cartoon(
    content: dict,
    post_text: str,
    item: dict,
    correction_instruction: str | None = None,
) -> bytes:
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        raise RuntimeError(
            "CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN must be set in backend/.env."
        )
    url = IMAGE_API_URL.format(account_id=account_id, model_id=MODEL_ID)
    prompt = build_image_prompt(content, post_text, item, correction_instruction)
    response = httpx.post(
        url,
        headers={"Authorization": f"Bearer {api_token}"},
        files={
            "prompt": (None, prompt),
            "width": (None, "1536"),
            "height": (None, "864"),
            "guidance": (None, "4"),
        },
        timeout=180.0,
    )

    try:
        response_data = response.json()
    except ValueError:
        response_data = None

    if response.status_code >= 400 or (response_data and response_data.get("success") is False):
        raise _response_error(response.status_code, response_data)

    encoded_image = (response_data or {}).get("result", {}).get("image")
    if not isinstance(encoded_image, str) or not encoded_image:
        raise CloudflareWorkersAIError(
            "Cloudflare Workers AI response did not contain a generated image."
        )
    if encoded_image.startswith("data:") and "," in encoded_image:
        encoded_image = encoded_image.split(",", 1)[1]
    try:
        image_bytes = base64.b64decode(encoded_image, validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise CloudflareWorkersAIError(
            "Cloudflare Workers AI returned invalid image data."
        ) from exc

    _image_extension(image_bytes)
    return image_bytes
