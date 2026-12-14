import type { AppEnv } from "@/server/config/env";
import type { CookieDirective } from "./types";

export const SESSION_COOKIE_NAME = "applysmart_session";

/**
 * Build cookie attributes. `Secure` is set only in production. There is
 * deliberately no `Domain`, so the cookie is host-only.
 */
export function buildCookieDirective(
  value: string,
  maxAge: number,
  appEnv: AppEnv,
): CookieDirective {
  return {
    name: SESSION_COOKIE_NAME,
    value,
    maxAge: Math.max(0, Math.floor(maxAge)),
    httpOnly: true,
    secure: appEnv === "production",
    sameSite: "lax",
    path: "/",
  };
}

/** Expire the session cookie without changing its other attributes. */
export function clearCookieDirective(appEnv: AppEnv): CookieDirective {
  return buildCookieDirective("", 0, appEnv);
}

/** Serialize a `Set-Cookie` header value. */
export function serializeCookie(directive: CookieDirective): string {
  const parts = [
    `${directive.name}=${directive.value}`,
    `Max-Age=${directive.maxAge}`,
    "Path=/",
    "HttpOnly",
    "SameSite=Lax",
  ];
  if (directive.secure) parts.push("Secure");
  return parts.join("; ");
}

/** Read one cookie from a request's `Cookie` header. */
export function readCookieHeader(headers: Headers, name: string): string | null {
  const header = headers.get("cookie");
  if (header === null) return null;
  for (const pair of header.split(";")) {
    const index = pair.indexOf("=");
    if (index < 0) continue;
    const key = pair.slice(0, index).trim();
    if (key === name) return pair.slice(index + 1).trim();
  }
  return null;
}

/** Append a cookie instruction to the tRPC fetch-adapter response headers. */
export function writeCookie(headers: Headers, directive: CookieDirective): void {
  headers.append("set-cookie", serializeCookie(directive));
}
