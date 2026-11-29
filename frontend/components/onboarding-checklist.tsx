"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import { Check, ChevronRight, Rocket, X } from "lucide-react";
import { api } from "@/lib/api";
import type { OnboardingChecklist } from "@/lib/types";
import { GlassCard } from "@/components/ui";

export function OnboardingChecklistCard() {
  const [data, setData] = useState<OnboardingChecklist | null>(null);
  const [hidden, setHidden] = useState(false);

  useEffect(() => {
    api.onboardingChecklist().then(setData);
  }, []);

  if (!data || data.dismissed || hidden || data.done_count === data.total) return null;

  const pct = Math.round((data.done_count / data.total) * 100);

  const dismiss = async () => {
    setHidden(true);
    await api.dismissChecklist();
  };

  return (
    <GlassCard className="relative overflow-hidden">
      <button
        onClick={dismiss}
        aria-label="Dismiss checklist"
        className="absolute right-4 top-4 text-zinc-500 hover:text-zinc-300 transition-colors"
      >
        <X className="h-4 w-4" />
      </button>

      <div className="flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-violet-500/15 text-violet-300">
          <Rocket className="h-4.5 w-4.5" />
        </span>
        <div>
          <h3 className="text-sm font-semibold text-zinc-100">Launch checklist</h3>
          <p className="text-xs text-zinc-400">
            {data.done_count} of {data.total} steps to your first send
          </p>
        </div>
      </div>

      <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-zinc-800">
        <motion.div
          className="h-full rounded-full bg-gradient-to-r from-violet-500 to-cyan-400"
          initial={{ width: 0 }}
          animate={{ width: `${pct}%` }}
          transition={{ duration: 0.6, ease: "easeOut" }}
        />
      </div>

      <ul className="mt-4 space-y-1">
        {data.steps.map((s) => (
          <li key={s.key}>
            <Link
              href={s.href}
              className={`group flex items-center gap-3 rounded-lg px-3 py-2 transition-colors ${
                s.done ? "opacity-55" : "hover:bg-zinc-800/60"
              }`}
            >
              <span
                className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[10px] ${
                  s.done
                    ? "border-emerald-400/50 bg-emerald-400/15 text-emerald-300"
                    : "border-zinc-700 text-zinc-600 group-hover:border-zinc-500"
                }`}
              >
                {s.done ? <Check className="h-3 w-3" /> : ""}
              </span>
              <span className="min-w-0 flex-1">
                <span className={`block text-[13px] ${s.done ? "text-zinc-500 line-through" : "text-zinc-200"}`}>
                  {s.title}
                </span>
                {!s.done && <span className="block truncate text-[11px] text-zinc-500">{s.hint}</span>}
              </span>
              {!s.done && (
                <ChevronRight className="h-3.5 w-3.5 text-zinc-600 transition-transform group-hover:translate-x-0.5 group-hover:text-violet-300" />
              )}
            </Link>
          </li>
        ))}
      </ul>
    </GlassCard>
  );
}
