# Zero-Cost Cloud Clipping Automation Setup (`@thedailybyte__`)

This pipeline runs **100% in the cloud at \$0/month** on GitHub Actions, with **no credit card required**:
- **Content Rewards** (filtered for Tech/AI/Business campaigns, ranked by RPM & budget)
- **Groq Whisper** (`whisper-large-v3-turbo` free tier) + **Gemini 2.5 Flash** (free tier) for viral hook detection
- **FFmpeg + OpenCV** for 9:16 smart speaker cropping, top hook title, word-highlighted captions, and campaign watermark overlay
- **GitHub Releases** (built-in, \$0) for temporary public MP4 hosting during Instagram ingest
- **Official Instagram Graph API** (ban-safe Reels publishing)
- **Discord Webhook** for post confirmations & alerts

---

## 1. Instagram Graph API (Ban-Safe, \$0)

1. In the Instagram app for `@thedailybyte__`, go to **Settings -> Account type and tools -> Switch to professional account** (choose **Creator** or **Business**).
2. Link `@thedailybyte__` to a **Facebook Page** (create one for *The Daily Byte* if needed).
3. Go to [Meta for Developers](https://developers.facebook.com/) -> **My Apps -> Create App** (type: **Business**).
4. Add the **Instagram** product / Graph API permissions: `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`.
5. In **Graph API Explorer**, generate a User Access Token, exchange it for a **60-day Long-Lived Token**, and grab your `IG_USER_ID` via:
   `GET /me/accounts` -> Page ID -> `GET /{page-id}?fields=instagram_business_account`.

---

## 2. Free AI API Keys

- **Groq** (free tier Whisper + Llama fallback): [console.groq.com](https://console.groq.com/) -> Create API Key -> `GROQ_API_KEY`.
- **Google Gemini** (free tier `gemini-2.5-flash`): [aistudio.google.com](https://aistudio.google.com/) -> Create API Key -> `GEMINI_API_KEY`.

---

## 3. Content Rewards Session & Discord Webhook

1. **Discord Webhook**: In your Discord server, go to **Channel Settings -> Integrations -> Webhooks -> New Webhook -> Copy Webhook URL** -> `DISCORD_WEBHOOK_URL`.
2. **Content Rewards Auth**: Log into `contentrewards.com` in Chrome, open DevTools (`F12` -> **Network** tab), click on any campaigns API request, and copy either the `Cookie` header (`CONTENT_REWARDS_COOKIE`) or `Authorization: Bearer ...` token (`CONTENT_REWARDS_BEARER`).
   > [!NOTE]
   > If your session ever expires or Content Rewards requires a manual check, the pipeline stops safely and sends an alert to your Discord channel so you can refresh the secret.

---

## 4. Push to a Public GitHub Repo & Add Secrets

1. Push this repo to a **public** GitHub repository (public repos get **unlimited** free GitHub Actions minutes and allow Instagram Graph API to fetch temporary Release MP4 URLs—never commit `.env` or secrets to git).
2. In your GitHub repo, go to **Settings -> Secrets and variables -> Actions -> New repository secret** and add:
   - `CONTENT_REWARDS_COOKIE` (and/or `CONTENT_REWARDS_BEARER`)
   - `GROQ_API_KEY`
   - `GEMINI_API_KEY`
   - `IG_USER_ID`, `IG_ACCESS_TOKEN`
   - `DISCORD_WEBHOOK_URL`
   *(Note: `GITHUB_TOKEN` is provided automatically by GitHub Actions!)*
3. Go to **Actions -> Cloud Clip & Post (@thedailybyte__) -> Run workflow** with `dry_run = true` first to verify campaign discovery, then let the `cron` schedule post 2x/day automatically!
