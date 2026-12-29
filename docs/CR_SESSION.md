# Content Rewards session — permanent fix

Why submissions failed with `submitted: false`: the Content Rewards session
cookie stored in GitHub secrets expired, so submission requests got the
login page (HTML) instead of JSON. Content Rewards is passwordless
(email OTP / Google), so there is no password login to automate — the fix is
to keep one session alive forever and make refresh a one-click job.

## The system now

1. **Daily keep-alive + rotation** — the 16:30 IST health check
   (`scripts/health_check.py`) probes the session every day before the
   18:00/22:00 posting slots. Daily use keeps sliding-expiry sessions alive.
   If the server rotates cookies (`Set-Cookie`), the refreshed cookie +
   storage state are written back to the `CONTENT_REWARDS_COOKIE` and
   `CONTENT_REWARDS_STATE_JSON` GitHub secrets automatically
   (`cloud_clipper/cr_session.py`, raw values via `gh secret set` stdin).
2. **Early warning** — if the session is invalid, the health check reports
   **critical** and the Discord alert fires at 16:30 IST, before any posting
   slot can waste a clip. If rotation happens but the secret write-back
   token is missing, it reports **warn** with the exact fix.
3. **One-click refresh** — when a refresh is genuinely needed (password
   change, manual sign-out, long inactivity), run
   `scripts\refresh_cr_session.bat` (or `python scripts/refresh_cr_session.py`).
   It opens a dedicated browser profile, you log in once with OTP, and it
   exports the session straight into GitHub secrets. No cookie copying.

## Chrome profiles (Vishu's PC)

- **"useless" (Work)** — cookie profile: YouTube cookies + Content Rewards.
  Never sign out of it; don't use it for daily browsing.
- **"Vaishnavi"** — GitHub, Vercel, etc.
- Content Rewards account: **ayushjaiswal1204@gmail.com**
  (username `ayushjaiswal02`). One account per person — never create a
  second profile for submissions.

The refresh script uses its own persistent profile at
`~/.dailybyte-cr-profile` (override: `DAILYBYTE_CR_PROFILE_DIR`), separate
from Chrome, so Chrome sign-outs can't kill the pipeline session.

## One-time setup Vishu must do

### 1. REPO_SECRETS_TOKEN (unlocks all automatic write-backs)

Without this, neither IG token refresh nor CR cookie rotation can save
refreshed values back to GitHub secrets.

1. GitHub (in the "Vaishnavi" profile) → Settings → Developer settings →
   Fine-grained personal access tokens → Generate new token.
2. Repository access: only `vaishnavisinha400-tech/dailybyte-clipper`.
3. Permissions: **Secrets: Read and write** (Metadata read is automatic).
4. Expiry: longest available; set a calendar reminder before it lapses.
5. Repo → Settings → Secrets and variables → Actions → New repository
   secret: name `REPO_SECRETS_TOKEN`, value = the token.

### 2. Local refresh prerequisites (once, on the PC)

```
pip install playwright
playwright install chromium
gh auth login
```

### 3. First refresh (now, because the current cookie is expired)

Double-click `scripts\refresh_cr_session.bat` in `D:\clip`, log in as
ayushjaiswal1204@gmail.com, wait for "Done". Then the next health check /
posting run should show the session valid, and submissions should flip to
`submitted: true` (verify in `data/state.json` after the next slot — a post
alone doesn't prove submission).

## Rules

- Never print, paste, or commit cookie values. Scripts only log cookie
  names/counts. Secrets go through `gh secret set` stdin only.
- `data/content-rewards-state.json` is gitignored — keep it that way.
- If the health check says the session is critical, refresh the same day;
  clips posted while the session is dead earn no credit.
