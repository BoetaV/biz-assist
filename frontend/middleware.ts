import { NextResponse, type NextRequest } from "next/server";

// `ba_session` is a non-secret hint set by the API next to the httpOnly tokens. It only decides
// which screen to show; every API call is still authenticated by the real tokens.
const SESSION_HINT = "ba_session";
const AUTH_PAGES = ["/login", "/register", "/forgot-password"];
// Customer-facing document links (/d/) and delivery sign-off (/p/): signed token, no login;
// and team invitations (the page itself asks the visitor to sign in or sign up).
const PUBLIC_PREFIXES = ["/d/", "/invite/", "/p/"];
// Marketing and legal pages: anyone may read them.
// The reset link works whether or not this browser is signed in.
const PUBLIC_PAGES = ["/privacy", "/reset-password"];

export function middleware(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  if (PUBLIC_PREFIXES.some((p) => pathname.startsWith(p))) return NextResponse.next();
  if (PUBLIC_PAGES.includes(pathname)) return NextResponse.next();
  const signedIn = req.cookies.has(SESSION_HINT);
  // The landing page is for visitors; signed-in owners go straight to work.
  if (pathname === "/") {
    return signedIn ? NextResponse.redirect(new URL("/dashboard", req.url)) : NextResponse.next();
  }
  const onAuthPage = AUTH_PAGES.some((p) => pathname.startsWith(p));

  if (!signedIn && !onAuthPage) {
    const url = new URL("/login", req.url);
    url.searchParams.set("next", pathname + search);
    return NextResponse.redirect(url);
  }
  if (signedIn && onAuthPage) {
    const next = req.nextUrl.searchParams.get("next");
    const safe = next && next.startsWith("/") && !next.startsWith("//") ? next : "/dashboard";
    return NextResponse.redirect(new URL(safe, req.url));
  }
  return NextResponse.next();
}

export const config = {
  // Everything except API proxy, static files and PWA assets.
  matcher: ["/((?!api|media|_next|favicon.ico|icon|apple-icon|manifest.webmanifest).*)"],
};
