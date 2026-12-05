"""Automated AI/Tech & SaaS LinkedIn post generator and publisher."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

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

    prompt = f"""You are helping build an authentic, emerging personal brand on LinkedIn focused on AI, Tech, and SaaS learning.

Below are today's trending articles/discussions:
{candidates_text}

Task:
1. Pick the single BEST item (index) that teaches something genuinely useful to software engineers, AI builders, or SaaS founders.
2. Write an engaging, educational LinkedIn post based on that topic.

Strict style rules:
- Focus on *what we can learn* (practical insight, mental model, or architectural/product takeaway), not just summarizing news.
- Start with a sharp 1-2 line hook that stops the scroll without sounding like clickbait.
- Use short, scannable paragraphs (1-2 sentences each) and plain bullet points (use "•" or "→", NOT Markdown "**bold**" or "*italics*" because LinkedIn does not render Markdown).
- Length: 140 to 230 words.
- End with a thoughtful question to invite discussion, plus 3-4 relevant hashtags on the last line (e.g. #AI #SaaS #TechLearning #SoftwareEngineering).
- Do NOT include the raw URL inside the post body unless essential; keep the focus on the insight.
- BANNED clichés: "In today's fast-paced world", "Game-changer", "Delve", "Buckle up", "Let's dive in", "Revolutionize", "Unleash". Sound like a thoughtful human practitioner sharing notes.

Return ONLY valid JSON with this exact schema:
{{
  "selected_index": 0,
  "post_text": "The full LinkedIn post text ready to publish",
  "image_prompt": "A concise visual prompt (15-25 words) for a clean, modern tech diagram or illustration matching the post topic (e.g. microservices architecture diagram, dark slate background, minimal vector style, no text)"
}}"""

    payload: dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.7,
            "responseMimeType": "application/json",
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
    result = json.loads(raw_text)

    idx = int(result.get("selected_index", 0))
    if idx < 0 or idx >= len(candidates):
        idx = 0

    post_text = (result.get("post_text") or "").strip()
    # Clean any accidental markdown bold/italic markers
    post_text = post_text.replace("**", "")

    if not post_text:
        raise ValueError("Gemini returned an empty post_text.")

    image_prompt = (result.get("image_prompt") or "").strip()
    if not image_prompt:
        image_prompt = f"Clean modern tech architecture diagram illustrating {candidates[idx]['title']}, minimal vector style, dark background, no text"

    return {
        "post_text": post_text,
        "image_prompt": image_prompt,
        "selected_title": candidates[idx]["title"],
        "selected_link": candidates[idx]["link"],
    }


def generate_topic_image(image_prompt: str) -> bytes | None:
    """Generate a topic-relevant image for free via Pollinations.ai."""
    encoded = quote(image_prompt, safe="")
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1200&height=627&nologo=true"
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=60)
        resp.raise_for_status()
        if resp.headers.get("content-type", "").startswith("image/") and len(resp.content) > 1000:
            return resp.content
    except requests.RequestException as exc:
        print(f"[warn] Image generation failed, falling back to text-only: {exc}", file=sys.stderr)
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

    if dry_run:
        print("[dry-run] Skipping image generation, LinkedIn publish, and history update.")
        return 0

    image_urn: str | None = None
    print("Generating topic image...")
    image_bytes = generate_topic_image(generated["image_prompt"])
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
