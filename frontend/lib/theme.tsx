"use client";
import { useCallback, useEffect, useState } from "react";

export type ThemeName = "light" | "slate" | "midnight";
export const THEMES: ThemeName[] = ["light", "slate", "midnight"];
const KEY = "cr-theme";
const DEFAULT: ThemeName = "light";

export function getTheme(): ThemeName {
  if (typeof document === "undefined") return DEFAULT;
  const t = document.documentElement.dataset.theme;
  return (THEMES as string[]).includes(t ?? "") ? (t as ThemeName) : DEFAULT;
}

export function applyTheme(t: ThemeName) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem(KEY, t); } catch { /* private mode */ }
}

/** Reactive theme accessor — re-renders consumers on switch. */
export function useTheme(): [ThemeName, (t: ThemeName) => void] {
  const [theme, setThemeState] = useState<ThemeName>(DEFAULT);
  useEffect(() => { setThemeState(getTheme()); }, []);
  const setTheme = useCallback((t: ThemeName) => {
    applyTheme(t);
    setThemeState(t);
  }, []);
  return [theme, setTheme];
}
