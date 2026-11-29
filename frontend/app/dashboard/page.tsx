"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Campaign, FunnelStage, MetricsSummary, RevenueOut } from "@/lib/types";
import { mock } from "@/lib/mock";
import { AgentTerminal } from "@/components/agent-terminal";
import { ApprovalDrawer } from "@/components/approval-drawer";
import { EngagementArea, FunnelChart } from "@/components/charts";
import { MetricsCards } from "@/components/metrics-cards";
import { OnboardingChecklistCard } from "@/components/onboarding-checklist";
import { GlassCard, SectionTitle, StatusBadge } from "@/components/ui";

const ENGAGEMENT = Array.from({ length: 14 }, (_, i) => ({
  day: `D-${13 - i}`,
  sent: 42 + Math.round(28 * Math.abs(Math.sin(i * 0.8))),
  replies: 4 + Math.round(8 * Math.abs(Math.sin(i * 1.3 + 1))),
}));

export default function CommandCenter() {
  const [metrics, setMetrics] = useState<MetricsSummary>(mock.summary);
  const [funnel, setFunnel] = useState<FunnelStage[]>(mock.funnel);
  const [campaigns, setCampaigns] = useState<Campaign[]>(mock.campaigns);
  const [revenue, setRevenue] = useState<RevenueOut | null>(null);

  useEffect(() => {
    api.summary().then(setMetrics);
    api.funnel().then(setFunnel);
    api.campaigns().then(setCampaigns);
    api.revenue().then(setRevenue);
    const t = setInterval(() => api.summary().then(setMetrics), 20000);
    return () => clearInterval(t);
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between">
        <SectionTitle
          eyebrow="Command center"
          title="Autonomous pipeline status"
          sub="Real-time view of the 4-agent cognitive core."
        />
        <div className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-wider text-zinc-500">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse-dot" />
          All systems nominal
        </div>
      </div>

      <MetricsCards m={metrics} />

      <OnboardingChecklistCard />

      <div className="grid gap-6 xl:grid-cols-5">
        <div className="xl:col-span-3">
          <AgentTerminal className="h-full" />
        </div>
        <div className="xl:col-span-2">
          <ApprovalDrawer />
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <GlassCard>
          <SectionTitle title="Conversion funnel" sub="Lead lifecycle across all campaigns" />
          <div className="mt-4"><FunnelChart stages={funnel} /></div>
        </GlassCard>
        <GlassCard>
          <SectionTitle title="Engagement velocity" sub="Dispatches vs replies — last 14 days" />
          <div className="mt-4"><EngagementArea data={ENGAGEMENT} /></div>
        </GlassCard>
      </div>

      {/* ---- revenue ledger ---- */}
      {revenue && revenue.total_cents > 0 && (
        <GlassCard glow>
          <div className="flex flex-wrap items-center gap-8">
            <div>
              <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">Total revenue</p>
              <p className="mt-1 text-3xl font-semibold text-gradient">${(revenue.total_cents / 100).toLocaleString()}</p>
            </div>
            <div>
              <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">Last 30 days</p>
              <p className="mt-1 text-2xl font-semibold text-emerald-300">${(revenue.last_30d_cents / 100).toLocaleString()}</p>
            </div>
            <div>
              <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">Payments</p>
              <p className="mt-1 text-2xl font-semibold text-white">{revenue.payments}</p>
            </div>
            <div className="flex gap-4">
              {Object.entries(revenue.by_kind).map(([k, v]) => (
                <div key={k}>
                  <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">{k.replace(/_/g, " ")}</p>
                  <p className="mt-1 font-mono text-sm text-cyan-300">${(v / 100).toLocaleString()}</p>
                </div>
              ))}
            </div>
          </div>
        </GlassCard>
      )}

      <GlassCard>
        <SectionTitle title="Active campaigns" sub="Caps and pipeline throughput" />
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-hairline font-mono text-[10px] uppercase tracking-wider text-zinc-500">
                <th className="pb-2 pr-4">Campaign</th>
                <th className="pb-2 pr-4">Status</th>
                <th className="pb-2 pr-4">Leads</th>
                <th className="pb-2 pr-4">LinkedIn cap</th>
                <th className="pb-2 pr-4">Email cap</th>
                <th className="pb-2">Created</th>
              </tr>
            </thead>
            <tbody>
              {campaigns.map((c) => (
                <tr key={c.id} className="border-b border-hairline/50 text-zinc-300 transition hover:bg-white/[0.02]">
                  <td className="py-3 pr-4 font-medium text-white">{c.name}</td>
                  <td className="py-3 pr-4"><StatusBadge status={c.status} /></td>
                  <td className="py-3 pr-4 font-mono">{c.lead_count}</td>
                  <td className="py-3 pr-4 font-mono text-cyan-300">{c.linkedin_daily_cap}/day</td>
                  <td className="py-3 pr-4 font-mono text-cyan-300">{c.email_daily_cap}/day</td>
                  <td className="py-3 font-mono text-zinc-500">{new Date(c.created_at).toLocaleDateString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </GlassCard>
    </div>
  );
}
