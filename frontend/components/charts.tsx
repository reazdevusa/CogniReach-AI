"use client";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from "recharts";
import type { FunnelStage } from "@/lib/types";

const FUNNEL_COLORS = ["#3f3d8a", "#5b54c7", "#7c6cf8", "#9d8fff", "#22d3ee"];

export function FunnelChart({ stages }: { stages: FunnelStage[] }) {
  return (
    <ResponsiveContainer width="100%" height={240}>
      <BarChart data={stages} layout="vertical" margin={{ left: 8, right: 24 }}>
        <CartesianGrid stroke="rgba(255,255,255,0.05)" horizontal={false} />
        <XAxis type="number" hide />
        <YAxis
          type="category" dataKey="stage" width={90}
          tick={{ fill: "#9ca3af", fontSize: 11, fontFamily: "JetBrains Mono" }}
          axisLine={false} tickLine={false}
        />
        <Tooltip
          cursor={{ fill: "rgba(255,255,255,0.03)" }}
          contentStyle={{ background: "#0d0e14", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 12, fontSize: 12 }}
        />
        <Bar dataKey="count" radius={[0, 8, 8, 0]} barSize={22}>
          {stages.map((_, i) => (
            <Cell key={i} fill={FUNNEL_COLORS[i % FUNNEL_COLORS.length]} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function EngagementArea({ data }: { data: { day: string; sent: number; replies: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height={240}>
      <AreaChart data={data} margin={{ left: -20, right: 8 }}>
        <defs>
          <linearGradient id="gSent" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#7c6cf8" stopOpacity={0.45} />
            <stop offset="100%" stopColor="#7c6cf8" stopOpacity={0} />
          </linearGradient>
          <linearGradient id="gReplies" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.4} />
            <stop offset="100%" stopColor="#22d3ee" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
        <XAxis dataKey="day" tick={{ fill: "#6b7280", fontSize: 10, fontFamily: "JetBrains Mono" }} axisLine={false} tickLine={false} />
        <YAxis tick={{ fill: "#6b7280", fontSize: 10, fontFamily: "JetBrains Mono" }} axisLine={false} tickLine={false} />
        <Tooltip contentStyle={{ background: "#0d0e14", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 12, fontSize: 12 }} />
        <Area type="monotone" dataKey="sent" stroke="#7c6cf8" strokeWidth={2} fill="url(#gSent)" />
        <Area type="monotone" dataKey="replies" stroke="#22d3ee" strokeWidth={2} fill="url(#gReplies)" />
      </AreaChart>
    </ResponsiveContainer>
  );
}
