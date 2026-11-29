"use client";
import { motion } from "framer-motion";
import { CalendarCheck, Coins, MailOpen, Reply, TrendingUp, Users } from "lucide-react";
import type { MetricsSummary } from "@/lib/types";
import { fmtNumber } from "@/lib/utils";

export function MetricsCards({ m }: { m: MetricsSummary }) {
  const cards = [
    { label: "Leads Processed", value: fmtNumber(m.leads_processed), icon: Users, delta: "+12.4%", tint: "text-accent-soft" },
    { label: "Pitches Sent", value: fmtNumber(m.pitches_sent), icon: TrendingUp, delta: "+8.1%", tint: "text-cyan-300" },
    { label: "Open Rate", value: `${m.open_rate}%`, icon: MailOpen, delta: "+3.2pt", tint: "text-cyan-300" },
    { label: "Reply Rate", value: `${m.reply_rate}%`, icon: Reply, delta: "+1.8pt", tint: "text-emerald-300" },
    { label: "Booked Calls", value: `${m.booked_calls}`, icon: CalendarCheck, delta: "+4", tint: "text-emerald-300" },
    { label: "Credits Left", value: fmtNumber(m.credits_remaining), icon: Coins, delta: "", tint: "text-amber-300" },
  ];
  return (
    <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
      {cards.map((c, i) => (
        <motion.div
          key={c.label}
          initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
          transition={{ delay: i * 0.05, duration: 0.4 }}
          className="glass glass-hover p-4"
        >
          <div className="flex items-center justify-between">
            <c.icon className={`h-4 w-4 ${c.tint}`} />
            {c.delta && <span className="font-mono text-[10px] text-emerald-400">{c.delta}</span>}
          </div>
          <p className="mt-3 font-mono text-2xl font-semibold tracking-tight text-white">{c.value}</p>
          <p className="mt-0.5 text-[11px] uppercase tracking-wider text-zinc-500">{c.label}</p>
        </motion.div>
      ))}
    </div>
  );
}
