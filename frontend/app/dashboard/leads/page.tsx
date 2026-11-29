"use client";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  BrainCircuit, CalendarCheck, Check, Download, ExternalLink, Newspaper, Pencil,
  Search, ShieldCheck, Users, X,
} from "lucide-react";
import { api } from "@/lib/api";
import type { Lead, LeadDetail, Meeting, Pitch } from "@/lib/types";
import { Badge, GlassCard, GlowButton, Input, SectionTitle, Select, StatusBadge, Textarea } from "@/components/ui";
import { relTime } from "@/lib/utils";

const STATUS_FILTERS = ["all", "new", "enriched", "awaiting_approval", "queued", "contacted", "replied", "paused",
  "meeting_booked", "meeting_attended", "deal_closed", "no_show", "converted"];

const MEETING_BADGE: Record<string, string> = {
  booked: "border-cyan-500/40 bg-cyan-500/10 text-cyan-300",
  attended: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  closed: "border-accent/40 bg-accent/10 text-accent-soft",
  no_show: "border-red-500/40 bg-red-500/10 text-red-300",
  cancelled: "border-zinc-600 bg-zinc-800/50 text-zinc-400",
};

export default function LeadsPage() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [selected, setSelected] = useState<LeadDetail | null>(null);
  const [pitches, setPitches] = useState<Pitch[]>([]);
  const [editingPitch, setEditingPitch] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [meetings, setMeetings] = useState<Meeting[]>([]);
  const [exporting, setExporting] = useState(false);

  const loadMeetings = () => api.meetings().then(setMeetings);
  useEffect(() => { api.leads().then(setLeads); loadMeetings(); }, []);

  const moveMeeting = async (id: string, action: "attended" | "no-show" | "closed") => {
    await api.markMeeting(id, action);
    loadMeetings();
    api.leads().then(setLeads);   // lead status mirrors the meeting
  };

  const filtered = useMemo(
    () => leads.filter((l) => {
      const q = search.toLowerCase();
      const hit = !q || [l.first_name, l.last_name, l.company_name, l.corporate_email, l.title]
        .some((f) => f?.toLowerCase().includes(q));
      return hit && (status === "all" || l.status === status);
    }),
    [leads, search, status],
  );

  const open = async (lead: Lead) => {
    setSelected(null);
    setEditingPitch(null);
    const [detail, ps] = await Promise.all([api.leadDetail(lead.id), api.leadPitches(lead.id)]);
    setSelected(detail);
    setPitches(ps);
  };

  return (
    <div className="space-y-6">
      <SectionTitle eyebrow="Lead intelligence" title="Enrichment feed" sub="Click any lead to inspect scraped footprints, verified gaps, and generated pitches." />

      {/* ---- meeting lifecycle & qualified-leads tracker ---- */}
      <GlassCard>
        <div className="flex items-center gap-2">
          <CalendarCheck className="h-4 w-4 text-cyan-300" />
          <h3 className="text-sm font-semibold text-white">Meeting lifecycle</h3>
          <span className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">
            booked → attended → closed · auto-pauses outreach on booking
          </span>
        </div>
        {meetings.length === 0 ? (
          <p className="mt-3 text-sm text-zinc-500">
            No meetings yet — when a prospect books via your Calendly link it lands here within seconds.
          </p>
        ) : (
          <div className="mt-4 space-y-2">
            {meetings.map((m) => (
              <div key={m.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-hairline bg-white/[0.02] px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-white">
                    {m.lead_name || m.invitee_email || "—"} <span className="text-zinc-500">· {m.company_name ?? "—"}</span>
                  </p>
                  <p className="font-mono text-[10px] text-zinc-500">
                    {m.scheduled_start ? new Date(m.scheduled_start).toLocaleString() : "time TBD"} · via {m.provider}
                  </p>
                </div>
                <span className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider ${MEETING_BADGE[m.status] ?? MEETING_BADGE.cancelled}`}>
                  {m.status.replace("_", " ")}
                </span>
                {m.meeting_url && (
                  <a href={m.meeting_url} target="_blank" className="text-cyan-300 hover:text-cyan-200"><ExternalLink className="h-4 w-4" /></a>
                )}
                {m.status === "booked" && (
                  <div className="flex gap-1.5">
                    <button onClick={() => moveMeeting(m.id, "attended")} className="rounded-md border border-emerald-500/40 px-2 py-1 text-[11px] text-emerald-300 hover:bg-emerald-500/10">Attended</button>
                    <button onClick={() => moveMeeting(m.id, "no-show")} className="rounded-md border border-red-500/40 px-2 py-1 text-[11px] text-red-300 hover:bg-red-500/10">No-show</button>
                  </div>
                )}
                {m.status === "attended" && (
                  <button onClick={() => moveMeeting(m.id, "closed")} className="rounded-md border border-accent/40 px-2 py-1 text-[11px] text-accent-soft hover:bg-accent/10">Deal closed</button>
                )}
              </div>
            ))}
          </div>
        )}
      </GlassCard>

      <GlassCard>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-56">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
            <Input className="pl-9" placeholder="Search name, company, email, title…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <Select className="w-52" value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUS_FILTERS.map((s) => <option key={s} value={s}>{s === "all" ? "All statuses" : s.replace(/_/g, " ")}</option>)}
          </Select>
          <GlowButton
            variant="ghost" className="px-3 py-1.5 text-xs"
            disabled={exporting || leads.length === 0}
            onClick={async () => {
              setExporting(true);
              try { await api.exportLeadsCsv(); } finally { setExporting(false); }
            }}
          >
            <Download className="h-3.5 w-3.5" /> {exporting ? "Exporting…" : "Export CSV"}
          </GlowButton>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-hairline font-mono text-[10px] uppercase tracking-wider text-zinc-500">
                <th className="pb-2 pr-4">Lead</th>
                <th className="pb-2 pr-4">Title</th>
                <th className="pb-2 pr-4">Company</th>
                <th className="pb-2 pr-4">Score</th>
                <th className="pb-2 pr-4">Status</th>
                <th className="pb-2">Ingested</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((l, i) => (
                <motion.tr
                  key={l.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.02 }}
                  onClick={() => open(l)}
                  className="cursor-pointer border-b border-hairline/50 text-zinc-300 transition hover:bg-accent/[0.06]"
                >
                  <td className="py-3 pr-4">
                    <p className="font-medium text-white">{l.first_name} {l.last_name}</p>
                    <p className="font-mono text-[10px] text-zinc-500">{l.corporate_email ?? l.linkedin_url ?? "—"}</p>
                  </td>
                  <td className="py-3 pr-4 text-zinc-400">{l.title}</td>
                  <td className="py-3 pr-4">{l.company_name}</td>
                  <td className="py-3 pr-4">
                    <span className={`font-mono ${l.priority_score >= 85 ? "text-emerald-300" : l.priority_score >= 70 ? "text-cyan-300" : "text-zinc-400"}`}>
                      {l.priority_score}
                    </span>
                  </td>
                  <td className="py-3 pr-4"><StatusBadge status={l.status} /></td>
                  <td className="py-3 font-mono text-[11px] text-zinc-500">{relTime(l.created_at)}</td>
                </motion.tr>
              ))}
            </tbody>
          </table>
          {filtered.length === 0 && leads.length === 0 && (
            <div className="py-14 text-center">
              <Users className="mx-auto h-8 w-8 text-zinc-600" />
              <p className="mt-3 text-sm text-zinc-300">No leads yet</p>
              <p className="mt-1 text-xs text-zinc-500">
                Create a campaign and upload a CSV — the pipeline takes it from there.
              </p>
              <Link href="/dashboard/campaigns">
                <GlowButton variant="ghost" className="mt-4 px-4 py-1.5 text-xs">Go to campaigns</GlowButton>
              </Link>
            </div>
          )}
          {filtered.length === 0 && leads.length > 0 && (
            <p className="py-10 text-center text-sm text-zinc-500">No leads match this filter.</p>
          )}
        </div>
      </GlassCard>

      {/* ---- slide-over drawer ---- */}
      <AnimatePresence>
        {selected && (
          <>
            <motion.div
              initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
              className="fixed inset-x-0 bottom-0 top-14 z-40 bg-black/60 backdrop-blur-sm"
              onClick={() => setSelected(null)}
            />
            <motion.aside
              initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }}
              transition={{ type: "spring", damping: 30, stiffness: 300 }}
              className="fixed bottom-0 right-0 top-14 z-50 w-full max-w-xl overflow-y-auto border-l border-hairline bg-obsidian/95 p-6 backdrop-blur-2xl"
            >
              <div className="flex items-start justify-between">
                <div>
                  <h2 className="text-xl font-semibold">{selected.first_name} {selected.last_name}</h2>
                  <p className="text-sm text-zinc-400">{selected.title} · {selected.company_name}</p>
                  <div className="mt-2 flex gap-2">
                    <StatusBadge status={selected.status} />
                    <Badge tone="violet">score {selected.priority_score}</Badge>
                  </div>
                </div>
                <button onClick={() => setSelected(null)} className="rounded-lg border border-hairline p-2 text-zinc-400 hover:bg-white/5">
                  <X className="h-4 w-4" />
                </button>
              </div>

              {/* tech footprint */}
              <div className="mt-6">
                <p className="mb-2 flex items-center gap-2 font-mono text-[10px] uppercase tracking-widest text-zinc-500">
                  <BrainCircuit className="h-3.5 w-3.5 text-accent-soft" /> Tech footprint
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {(selected.intelligence?.tech_stack ?? []).map((t) => (
                    <Badge key={t} tone="cyan" className="normal-case">{t}</Badge>
                  ))}
                  {!selected.intelligence?.tech_stack?.length && <span className="text-xs text-zinc-500">Enrichment pending…</span>}
                </div>
              </div>

              {/* verified gaps */}
              <div className="mt-6 space-y-3">
                <p className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-widest text-zinc-500">
                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-300" /> Verified gaps — evidence-grounded
                </p>
                {(selected.intelligence?.identified_gaps ?? []).map((g, i) => (
                  <div key={i} className="rounded-xl border border-hairline bg-white/[0.02] p-3.5">
                    <div className="flex items-center justify-between">
                      <p className="text-sm font-medium text-white">{g.title}</p>
                      <Badge tone="green">{Math.round(g.confidence * 100)}% conf</Badge>
                    </div>
                    <p className="mt-1 text-xs text-zinc-400">{g.description}</p>
                    <p className="mt-1 font-mono text-[11px] text-cyan-300">{g.quantified_impact}</p>
                    {g.evidence?.[0] && (
                      <p className="mt-2 border-l-2 border-accent/40 pl-2 font-mono text-[10px] italic text-zinc-500">
                        “{g.evidence[0].source_excerpt.slice(0, 140)}”
                      </p>
                    )}
                  </div>
                ))}
                {selected.intelligence?.identified_gaps?.length === 0 && (
                  <p className="text-xs text-zinc-500">No verified gaps — Agent 2 rejected all candidates for lack of source evidence.</p>
                )}
              </div>

              {/* news signals */}
              {(selected.intelligence?.news_signals?.length ?? 0) > 0 && (
                <div className="mt-6 space-y-2">
                  <p className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-widest text-zinc-500">
                    <Newspaper className="h-3.5 w-3.5 text-cyan-300" /> News signals
                  </p>
                  {selected.intelligence!.news_signals.map((n, i) => (
                    <div key={i} className="rounded-xl border border-hairline bg-white/[0.02] p-3">
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-xs font-medium text-zinc-200">{n.headline}</p>
                        <Badge tone="cyan">{n.category}</Badge>
                      </div>
                      <p className="mt-1 text-[11px] text-zinc-500">{n.snippet}</p>
                    </div>
                  ))}
                </div>
              )}

              {/* pitches */}
              <div className="mt-6 space-y-3">
                <p className="font-mono text-[10px] uppercase tracking-widest text-zinc-500">Generated pitches</p>
                {pitches.map((p) => (
                  <div key={p.id} className="rounded-xl border border-hairline bg-white/[0.02] p-4">
                    <div className="flex items-center justify-between">
                      <Badge tone="violet">{p.channel.replace(/_/g, " ")} · step {p.step}</Badge>
                      <StatusBadge status={p.dispatch_status} />
                    </div>
                    {p.subject && <p className="mt-2 font-mono text-xs text-accent-soft">Subject: {p.subject}</p>}
                    {editingPitch === p.id ? (
                      <div className="mt-2 space-y-2">
                        <Textarea rows={6} value={draft} onChange={(e) => setDraft(e.target.value)} className="font-mono text-xs" />
                        <div className="flex gap-2">
                          <GlowButton className="px-3 py-1.5 text-xs" onClick={async () => {
                            await api.editPitch(p.id, { full_body_text: draft });
                            setEditingPitch(null);
                            setPitches(await api.leadPitches(selected.id));
                          }}>Save</GlowButton>
                          <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => setEditingPitch(null)}>Cancel</GlowButton>
                        </div>
                      </div>
                    ) : (
                      <p className="mt-2 whitespace-pre-wrap text-[13px] leading-relaxed text-zinc-300">{p.full_body_text}</p>
                    )}
                    {p.dispatch_status === "pending_approval" && editingPitch !== p.id && (
                      <div className="mt-3 flex gap-2">
                        <GlowButton className="px-3 py-1.5 text-xs" onClick={async () => { await api.approvePitch(p.id); setPitches(await api.leadPitches(selected.id)); }}>
                          <Check className="h-3.5 w-3.5" /> Approve
                        </GlowButton>
                        <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => { setEditingPitch(p.id); setDraft(p.full_body_text); }}>
                          <Pencil className="h-3.5 w-3.5" /> Edit
                        </GlowButton>
                      </div>
                    )}
                  </div>
                ))}
                {pitches.length === 0 && <p className="text-xs text-zinc-500">Pitch synthesis queued — check back shortly.</p>}
              </div>

              {selected.linkedin_url && (
                <a href={selected.linkedin_url} target="_blank" rel="noreferrer"
                   className="mt-6 inline-flex items-center gap-1.5 text-xs text-accent-soft hover:underline">
                  <ExternalLink className="h-3.5 w-3.5" /> View LinkedIn profile
                </a>
              )}
            </motion.aside>
          </>
        )}
      </AnimatePresence>
    </div>
  );
}
