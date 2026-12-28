# DailyByte Command Center

Mobile-first dashboard for @thedailybyte__: today's slots, buffer, health,
earnings, clips, campaigns and one-tap pipeline actions. Reads pipeline JSON
(state, campaigns, insights, buffer, IG token state) from the GitHub repo
server-side; missing files render as empty states.

## Environment variables (Vercel → Project → Settings → Environment Variables)

| Variable | Required | Purpose |
|---|---|---|
| `DASHBOARD_PASSWORD` | **Yes, for controls** | Login password (min 8 chars). If unset, the site is **read-only**: viewing works, every mutation/action returns 403. |
| `GITHUB_TOKEN` | For writes/actions | Fine-grained PAT on `vaishnavisinha400-tech/dailybyte-clipper` with **Contents: read/write** (campaign saves) and **Actions: read/write** (workflow dispatch). Server-side only, never sent to the browser. |
| `DASHBOARD_SECRET` | Optional | Extra secret for signing session cookies. Defaults to a key derived from the password. Set it to rotate sessions without changing the password. |

After adding/changing env vars, redeploy (Vercel → Deployments → ⋯ → Redeploy)
unless GitHub auto-deploy picks up the next push.

## Security model

- Single-password login; HMAC-signed, httpOnly, SameSite=Lax session cookie (30 days).
- `proxy.ts` (Next 16) gates every mutating `/api/*` route; handlers re-check auth.
- Login rate-limited (8 attempts / 10 min / IP, per instance).
- "Post now" additionally requires an explicit in-UI confirm + server confirm token.
- No secrets in client code or the repo.

## Develop

```bash
npm install
DASHBOARD_PASSWORD=dev-password npm run dev
npm run build && npm run lint && npx tsc --noEmit
```

Without `DASHBOARD_PASSWORD`, local dev is read-only by design.
