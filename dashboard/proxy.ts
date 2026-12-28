import { NextResponse, type NextRequest } from "next/server";
import {
  SESSION_COOKIE,
  authConfigured,
  verifySessionToken,
} from "@/lib/server/auth";

/**
 * Next 16 proxy (formerly middleware).
 * - Mutating /api/* : always require auth; 403 in read-only mode.
 * - Pages: require login only when DASHBOARD_PASSWORD is configured,
 *   so Vishu is never locked out of viewing before setup.
 */
export async function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const method = request.method.toUpperCase();
  const isMutation = !["GET", "HEAD", "OPTIONS"].includes(method);
  const isAuthRoute = pathname.startsWith("/api/auth/");

  if (pathname.startsWith("/api/") && isMutation && !isAuthRoute) {
    if (!authConfigured()) {
      return NextResponse.json(
        {
          error:
            "Read-only mode: set DASHBOARD_PASSWORD in Vercel to enable controls.",
        },
        { status: 403 }
      );
    }
    const ok = await verifySessionToken(
      request.cookies.get(SESSION_COOKIE)?.value
    );
    if (!ok) {
      return NextResponse.json(
        { error: "Login required." },
        { status: 403 }
      );
    }
    return NextResponse.next();
  }

  if (
    authConfigured() &&
    !pathname.startsWith("/api/") &&
    pathname !== "/login"
  ) {
    const ok = await verifySessionToken(
      request.cookies.get(SESSION_COOKIE)?.value
    );
    if (!ok) {
      const url = request.nextUrl.clone();
      url.pathname = "/login";
      url.searchParams.set("next", pathname);
      return NextResponse.redirect(url);
    }
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|ico)$).*)"],
};
