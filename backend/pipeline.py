import asyncio
import time
import os
import json
import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv()
client = None

BSKY_PUBLIC_API = "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed"
PUBMED_ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_ESUMMARY = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"


class PostAnalysis(BaseModel):
    domain: str = Field(
        description="Must be one of: Science, Finance, Politics, Religion, Other"
    )
    is_eligible: bool = Field(
        description="True ONLY if domain is Science or Finance and primary topic is NOT political or religious."
    )
    exclusion_reason: str = Field(
        description="If is_eligible is False, brief reason (e.g., 'Political content excluded'). Otherwise empty string."
    )
    extracted_claim: str = Field(
        description="Core factual claim extracted from the post, or 'No verifiable factual claim' if opinion."
    )
    search_keywords: str = Field(
        description="2-4 concise keywords to search PubMed or financial facts if eligible, else empty."
    )
    manipulation_techniques: list[str] = Field(
        description="Observable techniques e.g. ['Guaranteed Returns', 'False Certainty', 'Cherry-Picked Data', 'Sensationalism'] or ['None detected']"
    )
    verdict: str = Field(
        description="One of: Supported, Contradicted, Misleading / Missing Context, Unverified (Insufficient Evidence), Not Assessable"
    )
    explanation: str = Field(
        description="2-3 sentence evidence-grounded explanation educating the user on how this claim works or misleads."
    )


async def fetch_bluesky_posts(handle: str, limit: int = 12) -> list[dict]:
    clean_handle = handle.strip().lstrip("@")
    async with httpx.AsyncClient(timeout=15.0) as http:
        resp = await http.get(
            BSKY_PUBLIC_API,
            params={"actor": clean_handle, "limit": limit, "filter": "posts_no_replies"},
        )
        resp.raise_for_status()
        data = resp.json()

    posts = []
    for item in data.get("feed", []):
        post = item.get("post", {})
        record = post.get("record", {})
        text = record.get("text", "").strip()
        if text:
            posts.append({
                "id": post.get("uri", ""),
                "text": text,
                "created_at": record.get("createdAt", ""),
                "author": post.get("author", {}).get("handle", clean_handle),
            })
    return posts


async def fetch_pubmed_evidence(keywords: str) -> list[dict]:
    if not keywords:
        return []
    try:
        async with httpx.AsyncClient(timeout=10.0) as http:
            search_resp = await http.get(
                PUBMED_ESEARCH,
                params={"db": "pubmed", "term": keywords, "retmax": 2, "retmode": "json"},
            )
            pmids = search_resp.json().get("esearchresult", {}).get("idlist", [])
            if not pmids:
                return []

            sum_resp = await http.get(
                PUBMED_ESUMMARY,
                params={"db": "pubmed", "id": ",".join(pmids), "retmode": "json"},
            )
            result = sum_resp.json().get("result", {})
            evidence = []
            for pmid in pmids:
                article = result.get(pmid, {})
                if article.get("title"):
                    evidence.append({
                        "title": article["title"],
                        "source": article.get("source", "PubMed"),
                        "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    })
            return evidence
    except Exception:
        return []


FALLBACK_MODELS = [
    "gemini-3.8-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.5-flash",
]

GROQ_MODELS = [
    "llama-3.1-8b-instant",
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
]


def validate_ai_configuration() -> None:
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not groq_key and not gemini_key:
        raise RuntimeError(
            "AI analysis is not configured. Set GROQ_API_KEY or GEMINI_API_KEY in backend/.env."
        )


def _get_gemini_client():
    global client

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is required for the Gemini fallback and Learning Moments."
        )
    if client is None:
        client = genai.Client(api_key=api_key)
    return client


def _call_groq(prompt: str) -> dict:
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if not groq_key:
        raise RuntimeError("GROQ_API_KEY not found in .env")

    schema_instruction = """
Return ONLY a valid JSON object matching this exact schema:
{
  "domain": "Science | Finance | Politics | Religion | Other",
  "is_eligible": true or false,
  "exclusion_reason": "string (empty if eligible)",
  "extracted_claim": "string",
  "search_keywords": "string (2-4 keywords if Science, else empty)",
  "manipulation_techniques": ["list", "of", "strings"],
  "verdict": "Supported | Contradicted | Misleading / Missing Context | Unverified (Insufficient Evidence) | Not Assessable",
  "explanation": "2-3 sentence evidence-grounded explanation"
}
"""
    last_err = None
    for model_name in GROQ_MODELS:
        try:
            resp = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {groq_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model_name,
                    "messages": [
                        {"role": "system", "content": schema_instruction},
                        {"role": "user", "content": prompt},
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                },
                timeout=20.0,
            )
            if resp.status_code == 429:
                time.sleep(2.0)
                continue
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            return json.loads(content)
        except Exception as e:
            last_err = e
            continue

    raise RuntimeError(f"All Groq models failed: {last_err}")

def analyze_post_with_llm(text: str, evidence_context: str = "") -> dict:
    prompt = f"""
You are VeriSense, an AI media literacy engine strictly restricted to SCIENTIFIC and FINANCIAL information.

STRICT SCOPE RULES:
1. Classify the post into: Science, Finance, Politics, Religion, or Other.
2. EXCLUDE (is_eligible = false) any post involving politics, government policy debates, elections, religion, or general chatter.
3. Only posts strictly about scientific/health claims or financial/investment claims get is_eligible = true.
4. For eligible posts, extract the factual claim, identify observable persuasion/manipulation techniques, and evaluate credibility based on retrieved evidence and established consensus.

Retrieved Reference Context (if any):
{evidence_context if evidence_context else "None retrieved yet."}

Post Text:
\"\"\"{text}\"\"\"
"""
    # Primary: Groq (high RPM/RPD free tier)
    try:
        return _call_groq(prompt)
    except Exception as groq_err:
        # Secondary: Gemini fallback
        gemini_client = _get_gemini_client()
        for model_name in FALLBACK_MODELS:
            try:
                response = gemini_client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=PostAnalysis,
                        temperature=0.1,
                    ),
                )
                return json.loads(response.text)
            except Exception:
                continue
        raise RuntimeError(f"Groq failed ({groq_err}) and Gemini quota is exhausted.")


async def _process_single_post(post: dict, semaphore: asyncio.Semaphore) -> tuple[str, dict]:
    async with semaphore:
        initial = await asyncio.to_thread(analyze_post_with_llm, post["text"])

        if not initial["is_eligible"] or initial["domain"] not in ("Science", "Finance"):
            return ("excluded", {
                "text": post["text"],
                "domain": initial["domain"],
                "reason": initial["exclusion_reason"] or f"Out of scope ({initial['domain']})",
            })

        evidence_links = []
        if initial["domain"] == "Science" and initial["search_keywords"]:
            evidence_links = await fetch_pubmed_evidence(initial["search_keywords"])
            if evidence_links:
                evidence_str = "\n".join(
                    [f"- {e['title']} ({e['url']})" for e in evidence_links]
                )
                initial = await asyncio.to_thread(analyze_post_with_llm, post["text"], evidence_str)

        return ("eligible", {
            "text": post["text"],
            "author": post.get("author", "Manual Input"),
            "analysis": initial,
            "evidence_links": evidence_links,
        })


async def run_pipeline(posts: list[dict]) -> dict:
    # Limit to 4 concurrent workers to stay safely within free-tier RPM limits
    semaphore = asyncio.Semaphore(4)
    tasks = [_process_single_post(post, semaphore) for post in posts]
    outcomes = await asyncio.gather(*tasks)

    eligible_results = [item for status, item in outcomes if status == "eligible"]
    excluded_results = [item for status, item in outcomes if status == "excluded"]

    return {
        "summary": {
            "total_scanned": len(posts),
            "eligible_count": len(eligible_results),
            "excluded_count": len(excluded_results),
        },
        "eligible_posts": eligible_results,
        "excluded_posts": excluded_results,
    }