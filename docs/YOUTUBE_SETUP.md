# YouTube Shorts cross-posting — free setup (one-time, ~15 min)

The pipeline already contains the uploader (`cloud_clipper/youtube_uploader.py`).
It stays **off** until three GitHub secrets exist. Only you can do this part,
because it needs your Google account login. Everything is free: the YouTube
Data API v3 free quota is 10,000 units/day and one upload costs ~1,600 units,
so 2 uploads/day (the pipeline cap) fits easily.

## Steps

1. Go to <https://console.cloud.google.com/> and create a project, e.g.
   `dailybyte-shorts` (no billing account needed).
2. **APIs & Services → Library** → search **YouTube Data API v3** → **Enable**.
3. **APIs & Services → OAuth consent screen**:
   - User type: **External**, app name `DailyByte`, your email as support/dev contact.
   - Add scope `https://www.googleapis.com/auth/youtube.upload`.
   - Add your own Google account (the one that owns the YouTube channel) as a
     **test user**. Note: while the app is in "Testing", refresh tokens expire
     after 7 days — click **Publish app** to move to production (no review is
     needed for your own use of the upload scope in most cases; if Google asks
     for verification, testing mode + weekly re-auth is the fallback).
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**:
   - Application type: **Desktop app**. Save the **Client ID** and **Client secret**.
5. Get a **refresh token** (one-time, on your PC):
   - Open this URL in your browser (replace `CLIENT_ID`):
     `https://accounts.google.com/o/oauth2/v2/auth?client_id=CLIENT_ID&redirect_uri=http://localhost:8765&response_type=code&scope=https://www.googleapis.com/auth/youtube.upload&access_type=offline&prompt=consent`
   - Approve with the channel's Google account. The browser will try to open
     `http://localhost:8765/?code=...` and fail to load — copy the `code=...`
     value from the address bar.
   - Exchange it (PowerShell):
     ```powershell
     Invoke-RestMethod -Method Post -Uri https://oauth2.googleapis.com/token -Body @{
       code = "PASTE_CODE"; client_id = "CLIENT_ID"; client_secret = "CLIENT_SECRET"
       redirect_uri = "http://localhost:8765"; grant_type = "authorization_code"
     }
     ```
   - Copy the `refresh_token` from the response. Never share or commit it.
6. In GitHub repo **Settings → Secrets and variables → Actions**, add:
   - `YT_CLIENT_ID`
   - `YT_CLIENT_SECRET`
   - `YT_REFRESH_TOKEN`
7. Done. The next 18:00/22:00 IST clip run will also upload the reel to
   YouTube Shorts (max 2/day, `YT_MAX_UPLOADS_PER_DAY`). Check the workflow
   log for `Cross-posted to YouTube Shorts: ...`.

## Notes

- Horror reels are **not** cross-posted yet (follow-up); campaign clips only.
- If a token expires, uploads skip silently and Instagram posting is unaffected.
- Create the YouTube channel first if you don't have one (same Google account).
