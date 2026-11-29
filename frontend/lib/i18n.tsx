"use client";
/** i18n foundation — lightweight locale provider with dictionary lookup.
 *
 * Deliberately not next-intl: that refactor touches routing/middleware across
 * the whole app. This gives every page a `useT()` hook today; message catalogs
 * grow per-feature, and a real router-level locale system can adopt the same
 * dictionaries later without re-translating.
 */
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { en } from "./locales/en";
import { es } from "./locales/es";

export type Locale = "en" | "es";
const DICTS: Record<Locale, Record<string, string>> = { en, es };
const STORAGE_KEY = "cr_locale";

interface I18nCtx {
  locale: Locale;
  setLocale: (l: Locale) => void;
  t: (key: string, fallback?: string) => string;
}

const Ctx = createContext<I18nCtx>({ locale: "en", setLocale: () => {}, t: (k, f) => f ?? k });

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>("en");

  useEffect(() => {
    const saved = localStorage.getItem(STORAGE_KEY) as Locale | null;
    if (saved && DICTS[saved]) setLocaleState(saved);
    else if (navigator.language?.startsWith("es")) setLocaleState("es");
  }, []);

  const setLocale = (l: Locale) => {
    setLocaleState(l);
    localStorage.setItem(STORAGE_KEY, l);
  };

  const t = (key: string, fallback?: string) =>
    DICTS[locale][key] ?? DICTS.en[key] ?? fallback ?? key;

  return <Ctx.Provider value={{ locale, setLocale, t }}>{children}</Ctx.Provider>;
}

export function useT() {
  return useContext(Ctx);
}
