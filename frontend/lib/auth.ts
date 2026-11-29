"use client";
/** Client-side auth session helpers + dashboard guard.
 * Three states: authenticated (JWT), demo (no backend or explicit demo mode),
 * or redirected to /login when a live backend says the session is missing. */
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

const TOKEN_KEY = "cr_token";
const DEMO_KEY = "cr_demo";

export function setToken(t: string) {
  localStorage.setItem(TOKEN_KEY, t);
  localStorage.removeItem(DEMO_KEY);
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function enterDemoMode() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.setItem(DEMO_KEY, "1");
}

export function isDemoMode(): boolean {
  if (typeof window === "undefined") return false;
  return !localStorage.getItem(TOKEN_KEY) && !!localStorage.getItem(DEMO_KEY);
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(DEMO_KEY);
}

export type GuardState = "checking" | "authed" | "demo";

/** Dashboard guard. Without a token: if the API is live, bounce to /login;
 * if the API is unreachable (or demo mode chosen), render on demo data. */
export function useAuthGuard(): GuardState {
  const router = useRouter();
  const [state, setState] = useState<GuardState>("checking");

  useEffect(() => {
    if (getToken()) { setState("authed"); return; }
    if (isDemoMode()) { setState("demo"); return; }
    fetch("/api/backend/auth/me")
      .then((res) => {
        if (res.status === 401) router.replace("/login");
        else setState("demo"); // 404/proxy-error → backend not live → demo
      })
      .catch(() => setState("demo"));
  }, [router]);

  return state;
}
