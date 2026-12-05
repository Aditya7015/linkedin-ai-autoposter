"""One-time helper to fetch your LinkedIn Person URN from an OAuth access token."""

import json
import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    token = os.environ.get("LINKEDIN_ACCESS_TOKEN", "").strip()
    if not token:
        token = input("Paste your LinkedIn Access Token: ").strip()

    if not token:
        print("Error: No access token provided.", file=sys.stderr)
        return 1

    req = urllib.request.Request(
        "https://api.linkedin.com/v2/userinfo",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"LinkedIn API error {exc.code}: {body}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"Network error: {exc.reason}", file=sys.stderr)
        return 1

    sub = data.get("sub")
    if not sub:
        print(f"Unexpected response: {data}", file=sys.stderr)
        return 1

    print(f"\nName: {data.get('name', 'Unknown')}")
    print(f"Your LINKEDIN_PERSON_URN is:\n\nurn:li:person:{sub}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
