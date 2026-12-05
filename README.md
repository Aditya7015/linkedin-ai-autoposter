# LinkedIn AI/Tech & SaaS Autoposter (100% Free)

Automatically discovers trending AI, Tech, and SaaS articles 3 times a week, writes an educational personal-brand post using the Gemini API free tier, and publishes it to your personal LinkedIn profile via GitHub Actions.

## What's Inside
- `post.py` — Fetches fresh AI/SaaS RSS feeds, avoids duplicates via `posted_history.json`, generates a human-sounding learning post with Gemini, and publishes via LinkedIn's official `/rest/posts` API.
- `get_linkedin_urn.py` — One-time helper to fetch your `LINKEDIN_PERSON_URN`.
- `.github/workflows/linkedin_autopost.yml` — Runs every **Monday, Wednesday, and Friday at 04:00 UTC (9:30 AM IST)**, plus a manual **Run workflow** button with a `dry_run` option.

---

## Setup Guide (Takes ~10 Minutes)

### 1. Get a Free Gemini API Key
1. Open [Google AI Studio](https://aistudio.google.com/) and sign in.
2. Click **Get API Key** → **Create API key** (Free tier).
3. Save this key as `GEMINI_API_KEY`.

### 2. Create a Free LinkedIn Developer App
1. Go to the [LinkedIn Developer Portal](https://www.linkedin.com/developers/apps) and click **Create App**.
2. Link any LinkedIn Page (if you don't have one, you can create a quick personal-brand Page; posts will still go to your **personal profile**).
3. In the **Products** tab, add:
   - **Share on LinkedIn**
   - **Sign In with LinkedIn using OpenID Connect**
4. In the **Auth** tab, open LinkedIn's **OAuth 2.0 Token Generator** tool:
   - Select scopes: `openid`, `profile`, `w_member_social`.
   - Generate and copy your **Access Token** (`LINKEDIN_ACCESS_TOKEN`).
5. Get your **Person URN** by running the helper script locally:
   ```bash
   pip install -r requirements.txt
   python get_linkedin_urn.py
   ```
   Copy the output (e.g. `urn:li:person:xxxxxxxxxx`) as `LINKEDIN_PERSON_URN`.

> **Note on Token Expiry:** LinkedIn personal OAuth tokens expire every **60 days**. Every two months, regenerate the token in the LinkedIn Developer Portal and update the `LINKEDIN_ACCESS_TOKEN` secret in GitHub.

### 3. Push to a Private GitHub Repo & Add Secrets
1. Create a new **private** repository on GitHub and push this folder to it.
2. Go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `GEMINI_API_KEY`
   - `LINKEDIN_ACCESS_TOKEN`
   - `LINKEDIN_PERSON_URN`

### 4. Test Before Going Live
1. Go to the **Actions** tab in your GitHub repo.
2. Click **LinkedIn AI/SaaS Autopost** → **Run workflow**.
3. Check **dry_run = true** and run it.
4. Inspect the workflow logs to see the generated post! Once you're happy with the tone, run it with `dry_run = false` or let the Mon/Wed/Fri schedule take over.

---

## Customization
- **Schedule:** Edit the `cron` expression in `.github/workflows/linkedin_autopost.yml`.
- **Feeds:** Edit `RSS_FEEDS` in `post.py` to add your favorite AI/SaaS blogs or newsletters.
- **Voice & Prompt:** Adjust the prompt in `generate_linkedin_post()` inside `post.py`.
- **API Version:** If LinkedIn deprecates the default `LINKEDIN_API_VERSION` (`202601`), set the `LINKEDIN_API_VERSION` environment variable or update the default in `post.py`.
