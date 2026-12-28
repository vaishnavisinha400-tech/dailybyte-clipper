/**
 * Dashboard auth: single-password gate with HMAC-signed httpOnly cookie.
 * WebCrypto only, so the same code runs in proxy (edge) and route handlers.
 *
 * Security model:
 * - DASHBOARD_PASSWORD unset  -> read-only mode; every mutation returns 403.
 * - DASHBOARD_PASSWORD set    -> pages + mutations require a valid cookie.
 * - Cookie = base64url(payload).base64url(HMAC-SHA256(payload, key)),
 *   key derived from DASHBOARD_SECRET or the password itself.
 */
export const SESSION_COOKIE = "db_session";
const SESSION_TTL_MS = 30 * 24 * 60 * 60 * 1000;

export function dashboardPassword(): string | null {
  const pw = process.env.DASHBOARD_PASSWORD;
  return pw && pw.length >= 8 ? pw : null;
}
export function authConfigured(): boolean {
  return dashboardPassword() !== null;
}

function b64url(bytes: Uint8Array): string {
  let s = "";
  bytes.forEach((b) => (s += String.fromCharCode(b)));
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
function unb64url(s: string): Uint8Array {
  const pad = s.replace(/-/g, "+").replace(/_/g, "/");
  const bin = atob(pad + "=".repeat((4 - (pad.length % 4)) % 4));
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

async function hmacKey(): Promise<CryptoKey> {
  const secret =
    process.env.DASHBOARD_SECRET || dashboardPassword() || "unset";
  const material = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(`dailybyte-dashboard:${secret}`)
  );
  return crypto.subtle.importKey(
    "raw",
    material,
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign", "verify"]
  );
}

export async function createSessionToken(): Promise<string> {
  const payload = b64url(
    new TextEncoder().encode(
      JSON.stringify({ exp: Date.now() + SESSION_TTL_MS, v: 1 })
    )
  );
  const sig = await crypto.subtle.sign(
    "HMAC",
    await hmacKey(),
    new TextEncoder().encode(payload)
  );
  return `${payload}.${b64url(new Uint8Array(sig))}`;
}

export async function verifySessionToken(
  token: string | undefined | null
): Promise<boolean> {
  if (!token || !authConfigured()) return false;
  const [payload, sig] = token.split(".");
  if (!payload || !sig) return false;
  try {
    const ok = await crypto.subtle.verify(
      "HMAC",
      await hmacKey(),
      unb64url(sig) as BufferSource,
      new TextEncoder().encode(payload)
    );
    if (!ok) return false;
    const data = JSON.parse(new TextDecoder().decode(unb64url(payload)));
    return typeof data.exp === "number" && data.exp > Date.now();
  } catch {
    return false;
  }
}

/** Constant-time password compare via digest equality. */
export async function passwordMatches(candidate: string): Promise<boolean> {
  const pw = dashboardPassword();
  if (!pw) return false;
  const [a, b] = await Promise.all([
    crypto.subtle.digest("SHA-256", new TextEncoder().encode(candidate)),
    crypto.subtle.digest("SHA-256", new TextEncoder().encode(pw)),
  ]);
  const av = new Uint8Array(a);
  const bv = new Uint8Array(b);
  let diff = 0;
  for (let i = 0; i < av.length; i++) diff |= av[i] ^ bv[i];
  return diff === 0;
}

export function sessionCookieOptions() {
  return {
    httpOnly: true,
    sameSite: "lax" as const,
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: SESSION_TTL_MS / 1000,
  };
}
