"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ChevronDown, Globe, LogOut, Settings } from "lucide-react";
import { api } from "@/lib/api";
import { clearAuth, getToken } from "@/lib/auth";
import { useT, type Locale } from "@/lib/i18n";
import { ThemeSwitcher } from "@/components/theme-switcher";
import type { MeResponse } from "@/lib/types";
import { cn } from "@/lib/utils";

export function Topbar() {
  const router = useRouter();
  const pathname = usePathname();
  const { t, locale, setLocale } = useT();
  const [me, setMe] = useState<MeResponse | null>(null);
  const [demo, setDemo] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (getToken()) {
      api.me().then(setMe).catch(() => setDemo(true));
    } else {
      setDemo(true);
    }
  }, []);

  const name = demo ? "Demo User" : me?.full_name ?? "…";
  const email = demo ? "demo workspace" : me?.email ?? "";
  const company = demo ? "CogniReach Demo" : me?.company_name ?? "";
  const initials =
    name.split(" ").map((w) => w[0]).filter(Boolean).slice(0, 2).join("").toUpperCase() || "?";

  return (
    <header className="fixed left-60 right-0 top-0 z-[60] flex h-14 items-center justify-between border-b border-hairline bg-void/90 px-8 backdrop-blur-xl">
      <div className="truncate text-base font-semibold tracking-wide text-white">
        {company}
      </div>
      <div className="flex items-center gap-3">
        {/* background theme switcher */}
        <ThemeSwitcher />
        {/* locale switcher */}
        <div className="flex items-center gap-0.5 rounded-full border border-hairline bg-white/[0.03] px-1 py-0.5">
          <Globe className="mx-1 h-3 w-3 text-zinc-500" />
          {(["en", "es"] as Locale[]).map((l) => (
            <button
              key={l}
              onClick={() => setLocale(l)}
              className={cn(
                "rounded-full px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider transition",
                locale === l ? "bg-accent/20 text-white" : "text-zinc-500 hover:text-zinc-300",
              )}
            >
              {l}
            </button>
          ))}
        </div>
        <div className="relative">
        <button
          onClick={() => setOpen((v) => !v)}
          className="flex items-center gap-2.5 rounded-full border border-hairline bg-white/[0.03] py-1.5 pl-1.5 pr-3 transition hover:border-accent/40"
        >
          <div className="flex h-7 w-7 items-center justify-center rounded-full bg-gradient-to-br from-accent to-accent-cyan text-[10px] font-semibold text-white">
            {initials}
          </div>
          <span className="max-w-[160px] truncate text-sm text-zinc-200">{name}</span>
          {me && (
            <span className="rounded-full border border-accent/30 bg-accent/10 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider text-accent-soft">
              {me.plan_tier}
            </span>
          )}
          <ChevronDown className={cn("h-3.5 w-3.5 text-zinc-500 transition", open && "rotate-180")} />
        </button>
        {open && (
          <>
            <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
            <div className="absolute right-0 z-50 mt-2 w-60 overflow-hidden rounded-xl border border-hairline bg-obsidian shadow-glow-sm">
              <div className="border-b border-hairline px-4 py-3">
                <div className="truncate text-sm font-medium text-zinc-100">{name}</div>
                <div className="truncate text-xs text-zinc-500">{email}</div>
                {me && (
                  <div className="mt-1 truncate font-mono text-[10px] uppercase tracking-wider text-zinc-600">
                    {me.company_name} · {me.role}
                  </div>
                )}
              </div>
              <Link
                href="/dashboard/settings"
                onClick={() => setOpen(false)}
                className={cn(
                  "flex items-center gap-2.5 px-4 py-2.5 text-sm transition hover:bg-white/5",
                  pathname === "/dashboard/settings"
                    ? "bg-accent/10 text-accent-soft"
                    : "text-zinc-300",
                )}
              >
                <Settings className="h-4 w-4 text-zinc-500" />
                {t("topbar.settings")}
                {pathname === "/dashboard/settings" && (
                  <span className="ml-auto font-mono text-[9px] uppercase tracking-wider text-zinc-500">
                    current
                  </span>
                )}
              </Link>
              <button
                onClick={() => { clearAuth(); router.push("/login"); }}
                className="flex w-full items-center gap-2.5 px-4 py-2.5 text-sm text-red-300 transition hover:bg-white/5"
              >
                <LogOut className="h-4 w-4" />
                {t("topbar.sign_out")}
              </button>
            </div>
          </>
        )}
        </div>
      </div>
    </header>
  );
}
