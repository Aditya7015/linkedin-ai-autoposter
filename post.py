"""Automated AI/Tech & SaaS LinkedIn post generator and publisher."""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import feedparser
import requests

HISTORY_FILE = Path(__file__).parent / "posted_history.json"
MAX_HISTORY_ITEMS = 200

# Free, no-key-required RSS feeds focused on AI, Tech, and SaaS
RSS_FEEDS: list[dict[str, str]] = [
    {
        "name": "Hacker News (AI & SaaS)",
        "url": "https://hnrss.org/frontpage?q=AI+OR+SaaS+OR+LLM+OR+startup",
    },
    {
        "name": "TechCrunch AI",
        "url": "https://techcrunch.com/category/artificial-intelligence/feed/",
    },
    {
        "name": "Google News - AI & SaaS",
        "url": "https://news.google.com/rss/search?q=artificial+intelligence+OR+SaaS+engineering+when:3d&hl=en-US&gl=US&ceid=US:en",
    },
    {
        "name": "Dev.to AI",
        "url": "https://dev.to/feed/tag/ai",
    },
    {
        "name": "Dev.to SaaS",
        "url": "https://dev.to/feed/tag/saas",
    },
]

REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; LinkedInLearningBot/1.0)"
}


def load_history() -> list[dict[str, str]]:
    """Load previously posted article records."""
    if not HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_history(history: list[dict[str, str]]) -> None:
    """Persist posted article history, capped to MAX_HISTORY_ITEMS."""
    trimmed = history[-MAX_HISTORY_ITEMS:]
    HISTORY_FILE.write_text(
        json.dumps(trimmed, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def clean_html(raw: str) -> str:
    """Strip HTML tags and collapse whitespace."""
    text = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", text).strip()


def fetch_fresh_candidates(seen_links: set[str], limit: int = 12) -> list[dict[str, str]]:
    """Fetch recent, unposted AI/Tech/SaaS articles from RSS feeds."""
    candidates: list[dict[str, str]] = []

    for feed_info in RSS_FEEDS:
        try:
            resp = requests.get(feed_info["url"], headers=REQUEST_HEADERS, timeout=15)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.content)
        except requests.RequestException as exc:
            print(f"[warn] Failed to fetch {feed_info['name']}: {exc}", file=sys.stderr)
            continue

        for entry in parsed.entries[:5]:
            link = (entry.get("link") or "").strip()
            title = (entry.get("title") or "").strip()
            if not link or not title or link in seen_links:
                continue

            summary = clean_html(entry.get("summary") or entry.get("description") or "")
            candidates.append(
                {
                    "source": feed_info["name"],
                    "title": title,
                    "link": link,
                    "summary": summary[:400],
                }
            )
            seen_links.add(link)

            if len(candidates) >= limit:
                return candidates

    return candidates


def generate_linkedin_post(candidates: list[dict[str, str]], api_key: str) -> dict[str, str]:
    """Use Gemini API to pick the best topic and write an educational LinkedIn post."""
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    endpoint = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )

    candidates_text = "\n".join(
        f"[{i}] Title: {item['title']}\n    Source: {item['source']}\n    Summary: {item['summary']}\n    Link: {item['link']}"
        for i, item in enumerate(candidates)
    )

    prompt = f"""You are helping build an authentic, emerging personal brand on LinkedIn teaching practical software engineering (backend systems, microservices, DevOps, CI/CD, AI integration, LangChain/LangGraph, AWS, RabbitMQ, and full-stack architecture).

Below are today's trending tech/AI/SaaS items for inspiration:
{candidates_text}

Task:
1. Pick the BEST item (index) that connects to a practical software engineering or AI-systems lesson (e.g., backend architecture, microservices, message queues, CI/CD, cloud/AWS, or LLM/agent workflows).
2. Write an educational LinkedIn post teaching that engineering concept clearly.
3. Write a clean, simple Mermaid diagram (`flowchart LR` or `sequenceDiagram`) that visually illustrates the architecture or flow taught in the post.

Strict post style rules:
- Teach *how it works* or *why it matters* (concrete engineering takeaway, trade-off, or pattern).
- Start with a sharp 1-2 line hook.
- Use short, scannable paragraphs (1-2 sentences) and plain bullet points ("•" or "→", NO Markdown "**bold**" or "*italics*").
- Length: 150 to 240 words.
- End with a thoughtful engineering question + 3-4 hashtags (e.g. #SoftwareEngineering #Backend #Microservices #AI #DevOps).
- BANNED clichés: "In today's fast-paced world", "Game-changer", "Delve", "Buckle up", "Let's dive in", "Revolutionize", "Unleash".

Strict Mermaid diagram rules:
- Use `flowchart LR` (or `sequenceDiagram`) with 4 to 7 nodes max so it stays crisp and readable on mobile.
- Use simple alphanumeric node IDs (A, B, C...) and short labels in quotes, e.g. `A["API Gateway"] --> B["Auth Service"]`.
- Do NOT include markdown fences (no ```mermaid).

Return ONLY these four XML-style blocks (no extra commentary):
<selected_index>0</selected_index>
<post_text>
The full LinkedIn post text ready to publish
</post_text>
<image_prompt>
A detailed, modern 3D isometric tech illustration of the architecture or concept (20-30 words, clean dark slate and neon cyan/indigo lighting, high detail, no text)
</image_prompt>
<mermaid_code>
flowchart LR
  A["Client"] --> B["API Gateway"]
</mermaid_code>"""

    payload: dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.7,
        },
    }

    resp = None
    for attempt, delay in enumerate((0, 5, 15, 30), start=1):
        if delay:
            print(f"[warn] Gemini API temporary error, retrying in {delay}s (attempt {attempt}/4)...")
            time.sleep(delay)
        resp = requests.post(endpoint, json=payload, timeout=45)
        if resp.status_code not in (429, 500, 502, 503, 504):
            break

    assert resp is not None
    resp.raise_for_status()
    data = resp.json()

    raw_text = data["candidates"][0]["content"]["parts"][0]["text"]

    idx_match = re.search(r"<selected_index>\s*(\d+)\s*</selected_index>", raw_text)
    post_match = re.search(r"<post_text>\s*(.*?)\s*</post_text>", raw_text, re.DOTALL)
    img_prompt_match = re.search(r"<image_prompt>\s*(.*?)\s*</image_prompt>", raw_text, re.DOTALL)
    mermaid_match = re.search(r"<mermaid_code>\s*(.*?)\s*</mermaid_code>", raw_text, re.DOTALL)

    idx = int(idx_match.group(1)) if idx_match else 0
    if idx < 0 or idx >= len(candidates):
        idx = 0

    post_text = (post_match.group(1) if post_match else "").strip()
    # Clean any accidental markdown bold/italic markers
    post_text = post_text.replace("**", "")

    if not post_text:
        raise ValueError(f"Gemini returned an empty post_text. Raw output:\n{raw_text[:500]}")

    image_prompt = (img_prompt_match.group(1) if img_prompt_match else "").strip()
    if not image_prompt:
        image_prompt = f"Detailed modern 3D isometric tech illustration of {candidates[idx]['title']}, dark slate background, cyan and indigo lighting, no text"

    mermaid_code = (mermaid_match.group(1) if mermaid_match else "").strip()
    mermaid_code = re.sub(r"^```(?:mermaid)?\s*|\s*```$", "", mermaid_code).strip()

    return {
        "post_text": post_text,
        "image_prompt": image_prompt,
        "mermaid_code": mermaid_code,
        "selected_title": candidates[idx]["title"],
        "selected_link": candidates[idx]["link"],
    }


def generate_cloudflare_flux_image(
    image_prompt: str,
    account_id: str,
    api_token: str,
) -> bytes | None:
    """Generate a detailed, watermark-free image using FLUX.1-schnell on Cloudflare Workers AI (free tier)."""
    if not account_id or not api_token or not image_prompt:
        return None
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
        "/ai/run/@cf/black-forest-labs/flux-1-schnell"
    )
    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
    }
    try:
        resp = requests.post(
            url,
            headers=headers,
            json={"prompt": image_prompt, "steps": 6},
            timeout=90,
        )
        resp.raise_for_status()
        payload = resp.json()
        b64_image = (payload.get("result") or {}).get("image")
        if payload.get("success") and b64_image:
            data = base64.b64decode(b64_image)
            if len(data) > 5000:
                return data
    except (requests.RequestException, ValueError) as exc:
        print(f"[warn] Cloudflare FLUX image generation failed: {exc}", file=sys.stderr)
    return None


def generate_flux_image(image_prompt: str, hf_token: str) -> bytes | None:
    """Generate a detailed, watermark-free image using FLUX.1-schnell via Hugging Face InferenceClient."""
    if not hf_token or not image_prompt:
        return None
    try:
        from huggingface_hub import InferenceClient

        client = InferenceClient(provider="auto", api_key=hf_token)
        image = client.text_to_image(
            prompt=image_prompt,
            model="black-forest-labs/FLUX.1-schnell",
        )
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        data = buf.getvalue()
        if len(data) > 5000:
            return data
    except Exception as exc:
        print(f"[warn] Hugging Face FLUX image generation failed: {exc}", file=sys.stderr)
    return None


def render_mermaid_diagram(mermaid_code: str) -> bytes | None:
    """Render a Mermaid architecture diagram to a clean, watermark-free PNG via mermaid.ink."""
    if not mermaid_code:
        return None
    encoded = base64.urlsafe_b64encode(mermaid_code.encode("utf-8")).decode("ascii")
    url = f"https://mermaid.ink/img/{encoded}?type=png&theme=dark&bgColor=0f172a"
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=30)
        resp.raise_for_status()
        if resp.headers.get("content-type", "").startswith("image/") and len(resp.content) > 2000:
            return resp.content
    except requests.RequestException as exc:
        print(f"[warn] Mermaid diagram render failed: {exc}", file=sys.stderr)
    return None


def fetch_article_image(article_url: str) -> bytes | None:
    """Extract and download the article's og:image/twitter:image if available."""
    try:
        page_resp = requests.get(article_url, headers=REQUEST_HEADERS, timeout=15)
        page_resp.raise_for_status()
        html = page_resp.text[:100_000]
    except requests.RequestException as exc:
        print(f"[warn] Could not fetch article page for image: {exc}", file=sys.stderr)
        return None

    match = re.search(
        r'<meta[^>]+(?:property=["\']og:image["\']|name=["\']twitter:image["\'])[^>]+content=["\']([^"\']+)["\']',
        html,
        re.IGNORECASE,
    ) or re.search(
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property=["\']og:image["\']|name=["\']twitter:image["\'])',
        html,
        re.IGNORECASE,
    )
    if not match:
        return None

    img_url = match.group(1).strip()
    if not img_url.startswith(("http://", "https://")):
        return None

    try:
        img_resp = requests.get(img_url, headers=REQUEST_HEADERS, timeout=20)
        img_resp.raise_for_status()
        if img_resp.headers.get("content-type", "").startswith("image/") and len(img_resp.content) > 5000:
            return img_resp.content
    except requests.RequestException as exc:
        print(f"[warn] Could not download article image: {exc}", file=sys.stderr)
    return None


def upload_image_to_linkedin(image_bytes: bytes, access_token: str, person_urn: str) -> str:
    """Upload image bytes to LinkedIn and return the image URN."""
    api_version = os.environ.get("LINKEDIN_API_VERSION", "202601")
    init_url = "https://api.linkedin.com/rest/images?action=initializeUpload"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
        "LinkedIn-Version": api_version,
    }
    init_resp = requests.post(
        init_url,
        headers=headers,
        json={"initializeUploadRequest": {"owner": person_urn}},
        timeout=30,
    )
    if init_resp.status_code not in (200, 201):
        raise RuntimeError(f"LinkedIn image init error {init_resp.status_code}: {init_resp.text}")

    value = init_resp.json()["value"]
    upload_url = value["uploadUrl"]
    image_urn = value["image"]

    put_resp = requests.put(
        upload_url,
        data=image_bytes,
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=60,
    )
    if put_resp.status_code not in (200, 201):
        raise RuntimeError(f"LinkedIn image upload error {put_resp.status_code}: {put_resp.text}")

    return image_urn


def publish_to_linkedin(
    post_text: str,
    access_token: str,
    person_urn: str,
    image_urn: str | None = None,
) -> str:
    """Publish a text (or image + text) post to a personal LinkedIn profile."""
    api_version = os.environ.get("LINKEDIN_API_VERSION", "202601")
    url = "https://api.linkedin.com/rest/posts"

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
        "LinkedIn-Version": api_version,
    }

    payload: dict[str, Any] = {
        "author": person_urn,
        "commentary": post_text,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    if image_urn:
        payload["content"] = {"media": {"id": image_urn}}

    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    if resp.status_code not in (200, 201):
        raise RuntimeError(
            f"LinkedIn API error {resp.status_code}: {resp.text}"
        )

    return resp.headers.get("x-restli-id", "published")


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-generate and publish a LinkedIn post.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate the post and print it without publishing to LinkedIn or updating history.",
    )
    args = parser.parse_args()

    dry_run = args.dry_run or os.environ.get("DRY_RUN", "").lower() == "true"

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        print("Error: GEMINI_API_KEY environment variable is required.", file=sys.stderr)
        return 1

    linkedin_token = os.environ.get("LINKEDIN_ACCESS_TOKEN", "").strip()
    person_urn = os.environ.get("LINKEDIN_PERSON_URN", "").strip()

    if not dry_run and (not linkedin_token or not person_urn):
        print(
            "Error: LINKEDIN_ACCESS_TOKEN and LINKEDIN_PERSON_URN are required unless --dry-run is set.",
            file=sys.stderr,
        )
        return 1

    history = load_history()
    seen_links = {item.get("link", "") for item in history}

    print("Fetching trending AI/Tech & SaaS topics...")
    candidates = fetch_fresh_candidates(seen_links)
    if not candidates:
        print("No fresh articles found across RSS feeds. Exiting cleanly.")
        return 0

    print(f"Found {len(candidates)} fresh topics. Generating post with Gemini...")
    generated = generate_linkedin_post(candidates, gemini_key)

    print("\n--- Selected Topic ---")
    print(f"Title: {generated['selected_title']}")
    print(f"Link:  {generated['selected_link']}")
    print(f"Image Prompt: {generated['image_prompt']}")
    print("\n--- Generated LinkedIn Post ---")
    print(generated["post_text"])
    print("-------------------------------\n")

    cf_account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    cf_api_token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    hf_token = os.environ.get("HF_TOKEN", "").strip()

    if dry_run:
        if cf_account_id and cf_api_token:
            print("Testing Cloudflare Workers AI FLUX.1-schnell image generation...")
            test_bytes = generate_cloudflare_flux_image(
                generated["image_prompt"], cf_account_id, cf_api_token
            )
            if test_bytes:
                print(f"[dry-run] Cloudflare FLUX image generated successfully ({len(test_bytes)} bytes).")
            else:
                print("[dry-run] Cloudflare FLUX failed; would fall back to Mermaid diagram.")
        elif hf_token:
            print("Testing Hugging Face FLUX.1-schnell image generation...")
            test_bytes = generate_flux_image(generated["image_prompt"], hf_token)
            if test_bytes:
                print(f"[dry-run] Hugging Face image generated successfully ({len(test_bytes)} bytes).")
            else:
                print("[dry-run] Hugging Face failed; would fall back to Mermaid diagram.")
        print("[dry-run] Skipping LinkedIn publish and history update.")
        return 0

    image_urn: str | None = None
    image_bytes: bytes | None = None

    if cf_account_id and cf_api_token:
        print("Generating detailed FLUX.1-schnell image via Cloudflare Workers AI...")
        image_bytes = generate_cloudflare_flux_image(
            generated["image_prompt"], cf_account_id, cf_api_token
        )

    if not image_bytes and hf_token:
        print("Generating detailed FLUX.1-schnell image via Hugging Face...")
        image_bytes = generate_flux_image(generated["image_prompt"], hf_token)

    if not image_bytes:
        print("Rendering Mermaid architecture diagram...")
        image_bytes = render_mermaid_diagram(generated["mermaid_code"])

    if not image_bytes:
        print("Falling back to article cover image...")
        image_bytes = fetch_article_image(generated["selected_link"])

    if image_bytes:
        print("Uploading image to LinkedIn...")
        image_urn = upload_image_to_linkedin(image_bytes, linkedin_token, person_urn)
        print(f"Uploaded image: {image_urn}")

    print("Publishing to LinkedIn...")
    post_id = publish_to_linkedin(generated["post_text"], linkedin_token, person_urn, image_urn)
    print(f"Successfully published! Post ID: {post_id}")

    history.append(
        {
            "title": generated["selected_title"],
            "link": generated["selected_link"],
            "post_id": post_id,
            "posted_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    save_history(history)
    print("Updated posted_history.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
