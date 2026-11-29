"use client";
import { useMemo, useState } from "react";
import { motion } from "framer-motion";

export function RoiCalculator() {
  const [leadsPerMonth, setLeadsPerMonth] = useState(600);
  const [dealSize, setDealSize] = useState(12000);
  const [replyRate, setReplyRate] = useState(14);

  const { meetings, pipeline, roi } = useMemo(() => {
    const meetings = Math.round(leadsPerMonth * (replyRate / 100) * 0.35);
    const pipeline = meetings * dealSize * 0.25;
    const roi = Math.max(0, Math.round((pipeline / 999) * 10) / 10);
    return { meetings, pipeline, roi };
  }, [leadsPerMonth, dealSize, replyRate]);

  const sliders: { label: string; value: number; set: (v: number) => void; min: number; max: number; step: number; fmt: (v: number) => string }[] = [
    { label: "Leads enriched / month", value: leadsPerMonth, set: setLeadsPerMonth, min: 100, max: 5000, step: 50, fmt: (v) => `${v}` },
    { label: "Average deal size", value: dealSize, set: setDealSize, min: 1000, max: 100000, step: 1000, fmt: (v) => `$${(v / 1000).toFixed(0)}k` },
    { label: "Reply rate", value: replyRate, set: setReplyRate, min: 2, max: 30, step: 1, fmt: (v) => `${v}%` },
  ];

  return (
    <div className="glass glow-border relative overflow-hidden p-8">
      <div className="pointer-events-none absolute -top-24 right-0 h-64 w-64 rounded-full bg-accent/20 blur-3xl" />
      <div className="grid gap-10 md:grid-cols-2">
        <div className="space-y-7">
          <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-accent-soft">Interactive ROI model</p>
          {sliders.map((s) => (
            <div key={s.label}>
              <div className="mb-2 flex items-center justify-between text-sm">
                <span className="text-zinc-300">{s.label}</span>
                <span className="font-mono text-cyan-300">{s.fmt(s.value)}</span>
              </div>
              <input
                type="range" min={s.min} max={s.max} step={s.step} value={s.value}
                onChange={(e) => s.set(Number(e.target.value))}
                className="h-1.5 w-full cursor-pointer appearance-none rounded-full bg-white/10 accent-accent"
              />
            </div>
          ))}
        </div>
        <div className="flex flex-col justify-center gap-5">
          {[
            { label: "Meetings booked / month", value: `${meetings}`, accent: false },
            { label: "Projected pipeline", value: `$${pipeline.toLocaleString()}`, accent: false },
            { label: "Return on $999/mo", value: `${roi}×`, accent: true },
          ].map((r) => (
            <motion.div
              key={r.label}
              initial={{ opacity: 0, x: 16 }}
              whileInView={{ opacity: 1, x: 0 }}
              viewport={{ once: true }}
              className="flex items-baseline justify-between border-b border-hairline pb-3"
            >
              <span className="text-sm text-zinc-400">{r.label}</span>
              <span className={`font-mono text-3xl font-semibold ${r.accent ? "text-gradient" : "text-white"}`}>
                {r.value}
              </span>
            </motion.div>
          ))}
        </div>
      </div>
    </div>
  );
}
