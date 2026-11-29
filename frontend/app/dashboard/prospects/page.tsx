"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Check, ExternalLink, Globe2, MailPlus, Pencil, Radar, RefreshCw, Send, Sparkles,
  Target, Trash2, Users, X,
} from "lucide-react";
import { api } from "@/lib/api";
import type { DiscoveryRun, DiscoveryRunIn, Prospect, ProspectStats } from "@/lib/types";
import { Badge, GlassCard, GlowButton, Input, SectionTitle, Select, Textarea } from "@/components/ui";
import { relTime } from "@/lib/utils";

const STATUS_FILTERS = ["all", "discovered", "shortlisted", "invite_drafted", "invited", "declined"];

const STATUS_BADGE: Record<string, string> = {
  discovered: "border-zinc-500/40 bg-zinc-500/10 text-zinc-300",
  shortlisted: "border-cyan-500/40 bg-cyan-500/10 text-cyan-300",
  invite_drafted: "border-accent/40 bg-accent/10 text-accent-soft",
  invited: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  declined: "border-zinc-700 bg-zinc-800/50 text-zinc-500",
};

const RUN_BADGE: Record<string, string> = {
  queued: "border-amber-500/40 bg-amber-500/10 text-amber-300",
  running: "border-cyan-500/40 bg-cyan-500/10 text-cyan-300",
  done: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  failed: "border-red-500/40 bg-red-500/10 text-red-300",
};

function scoreTone(v: number) {
  return v >= 70 ? "text-emerald-300" : v >= 40 ? "text-cyan-300" : "text-zinc-500";
}

function ProspectStatusBadge({ status }: { status: string }) {
  return (
    <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider ${STATUS_BADGE[status] ?? STATUS_BADGE.discovered}`}>
      {status.replace(/_/g, " ")}
    </span>
  );
}

export default function ProspectsPage() {
  const [prospects, setProspects] = useState<Prospect[]>([]);
  const [runs, setRuns] = useState<DiscoveryRun[]>([]);
  const [stats, setStats] = useState<ProspectStats | null>(null);
  const [sources, setSources] = useState<{ providers: string[]; apify: boolean; licensed: boolean; any: boolean } | null>(null);
  const [status, setStatus] = useState("all");
  const [minScore, setMinScore] = useState(0);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<Prospect | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState("");

  // invite editor state
  const [editSubject, setEditSubject] = useState("");
  const [editBody, setEditBody] = useState("");

  // recipient editor state
  const [editEmail, setEditEmail] = useState("");
  const [editLinkedin, setEditLinkedin] = useState("");
  const [editFirst, setEditFirst] = useState("");
  const [editLast, setEditLast] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [contactDirty, setContactDirty] = useState(false);

  // launcher form
  const [form, setForm] = useState<{
    name: string; roles: string; industries: string; geographies: string;
    keywords: string; need_terms: string; offer_context: string;
    size_min: string; size_max: string; max_results: string; seed_domains: string;
  }>({
    name: "", roles: "Founder, CEO, VP Sales, Head of Sales",
    industries: "marketing agency, consulting, b2b services",
    geographies: "United States", keywords: "",
    need_terms: "", offer_context: "", size_min: "", size_max: "",
    max_results: "25", seed_domains: "",
  });
  const [showLauncher, setShowLauncher] = useState(false);
  const [analyzeUrl, setAnalyzeUrl] = useState("");
  const [analyzeNotes, setAnalyzeNotes] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [analyzed, setAnalyzed] = useState<{ summary: string; reachable: boolean; needs_manual: boolean; reason: string } | null>(null);
  const [drafting, setDrafting] = useState<Set<string>>(new Set());
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const draftPollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  /** Watch queued invite drafts — polls until letters land or ~2min elapses. */
  const watchDrafts = useCallback((ids: string[]) => {
    setDrafting(new Set(ids));
    if (draftPollRef.current) clearInterval(draftPollRef.current);
    const deadline = Date.now() + 120_000;
    draftPollRef.current = setInterval(async () => {
      const ps = await api.prospects({});
      setProspects(ps);
      setOpen((prev) => {
        if (!prev) return prev;
        const cur = ps.find((x) => x.id === prev.id);
        if (cur && cur.invite_body && !prev.invite_body) {
          setEditSubject(cur.invite_subject ?? "");
          setEditBody(cur.invite_body);
        }
        return cur ?? prev;
      });
      const pending = ids.filter((id) => {
        const p = ps.find((x) => x.id === id);
        return p && !p.invite_body && p.status !== "invited";
      });
      if (!pending.length) {
        clearInterval(draftPollRef.current!); draftPollRef.current = null;
        setDrafting(new Set());
        setNotice(`${ids.length} invitation${ids.length > 1 ? "s" : ""} drafted — review and send.`);
      } else if (Date.now() > deadline) {
        clearInterval(draftPollRef.current!); draftPollRef.current = null;
        setDrafting(new Set());
        setNotice("Drafting is taking longer than usual — letters appear as they finish.");
      }
    }, 3500);
  }, []);

  const analyze = async () => {
    if (!analyzeUrl.trim()) return;
    setAnalyzing(true);
    try {
      const r = await api.analyzeUrl(analyzeUrl.trim(), analyzeNotes);
      setForm((f) => ({
        ...f,
        offer_context: r.offer_context || f.offer_context,
        roles: r.roles.join(", ") || f.roles,
        industries: r.industries.join(", ") || f.industries,
        geographies: r.geographies.join(", ") || f.geographies,
        keywords: r.keywords.join(", ") || f.keywords,
        need_terms: r.need_terms.join(", ") || f.need_terms,
      }));
      setAnalyzed({ summary: r.product_summary ?? "", reachable: r.reachable,
                    needs_manual: r.needs_manual, reason: r.reason });
      if (r.needs_manual) setNotice(r.reason);
      else setNotice("Product analyzed — review the derived targeting below, then launch.");
    } catch (e) {
      setAnalyzed(null);
      setNotice(e instanceof Error ? e.message : "Analysis failed — paste details into the notes field.");
    } finally { setAnalyzing(false); }
  };

  const load = useCallback(async () => {
    const [ps, rs, st, so] = await Promise.all([
      api.prospects({ status: status === "all" ? undefined : status, min_score: minScore || undefined }),
      api.prospectRuns(), api.prospectStats(), api.prospectSources(),
    ]);
    setProspects(ps); setRuns(rs); setStats(st); setSources(so);
    return rs;
  }, [status, minScore]);

  useEffect(() => { load(); }, [load]);

  // poll while any run is queued/running
  useEffect(() => {
    const active = runs.some((r) => r.status === "queued" || r.status === "running");
    if (active && !pollRef.current) {
      pollRef.current = setInterval(load, 4000);
    } else if (!active && pollRef.current) {
      clearInterval(pollRef.current); pollRef.current = null;
    }
    return () => { if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; } };
  }, [runs, load]);

  // stop the draft watcher on unmount
  useEffect(() => () => {
    if (draftPollRef.current) clearInterval(draftPollRef.current);
  }, []);

  const csv = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
  const int = (s: string) => (s.trim() ? parseInt(s, 10) : null);

  const launch = async () => {
    setBusy("launch");
    try {
      const body: DiscoveryRunIn = {
        name: form.name || `Scout run ${new Date().toLocaleDateString()}`,
        roles: csv(form.roles), industries: csv(form.industries),
        geographies: csv(form.geographies), keywords: csv(form.keywords),
        need_terms: csv(form.need_terms), offer_context: form.offer_context,
        company_size_min: int(form.size_min), company_size_max: int(form.size_max),
        seed_domains: form.seed_domains.split(/[\n,]+/).map((x) => x.trim()).filter(Boolean),
        max_results: int(form.max_results) ?? 25,
      };
      await api.discoverProspects(body);
      setNotice("Scout is hunting — prospects appear as they're scored.");
      setShowLauncher(false);
      await load();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Discovery failed to start");
    } finally { setBusy(null); }
  };

  const filtered = prospects.filter((p) => {
    const q = search.toLowerCase();
    return !q || [p.first_name, p.last_name, p.company_name, p.title, p.corporate_email]
      .some((f) => f?.toLowerCase().includes(q));
  });

  const toggle = (id: string) => {
    const next = new Set(selected);
    next.has(id) ? next.delete(id) : next.add(id);
    setSelected(next);
  };
  const toggleAll = () => {
    setSelected(selected.size === filtered.length ? new Set() : new Set(filtered.map((p) => p.id)));
  };

  const bulk = async (action: "shortlist" | "decline" | "draft" | "send") => {
    const ids = [...selected];
    if (!ids.length) return;
    setBusy(action);
    try {
      if (action === "shortlist") await api.shortlistProspects(ids);
      if (action === "decline") await api.declineProspects(ids);
      if (action === "draft") {
        await api.draftInvites(ids);
        setNotice(`Agents are writing ${ids.length} invitation${ids.length > 1 ? "s" : ""}…`);
        watchDrafts(ids);
      }
      if (action === "send") {
        const r = await api.sendInvites(ids);
        setNotice(`${r.promoted} invitation${r.promoted === 1 ? "" : "s"} queued — they ride the normal send window.`);
      }
      setSelected(new Set());
      await load();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Action failed");
    } finally { setBusy(null); }
  };

  const openDrawer = (p: Prospect) => {
    setOpen(p);
    setEditSubject(p.invite_subject ?? "");
    setEditBody(p.invite_body ?? "");
    setEditEmail(p.corporate_email ?? "");
    setEditLinkedin(p.linkedin_url ?? "");
    setEditFirst(p.first_name ?? "");
    setEditLast(p.last_name ?? "");
    setEditPhone(p.phone ?? "");
    setContactDirty(false);
  };

  const saveContact = async () => {
    if (!open) return;
    const body = {
      corporate_email: editEmail, linkedin_url: editLinkedin,
      first_name: editFirst, last_name: editLast, phone: editPhone,
    };
    const updated = await api.updateProspect(open.id, body);
    setOpen(updated);
    await load();
    setContactDirty(false);
    setNotice("Recipient saved.");
  };

  const saveInvite = async () => {
    if (!open) return;
    await api.updateProspect(open.id, { invite_subject: editSubject, invite_body: editBody });
    await load();
    setOpen({ ...open, invite_subject: editSubject, invite_body: editBody });
    setNotice("Invitation saved.");
  };

  return (
    <div className="space-y-6">
      <SectionTitle
        eyebrow="Prospect Scout"
        title="Find people who need you"
        sub="Point the agents at your product URL — they derive the offer & ICP, hunt the public web (or your licensed sources) for matching buyers, scan each company for live need signals, and score how badly they need it. Shortlist the best, and the agents write each invitation."
      />

      {/* ---- stats ---- */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          { label: "Discovered", value: stats?.total ?? 0, icon: Radar },
          { label: "Avg need score", value: stats?.avg_need_score ?? 0, icon: Target },
          { label: "Invite-ready", value: stats?.invite_drafted ?? 0, icon: MailPlus },
          { label: "Invited", value: stats?.invited ?? 0, icon: Send },
        ].map((s) => (
          <GlassCard key={s.label} className="!p-4">
            <div className="flex items-center gap-2 text-zinc-500">
              <s.icon className="h-3.5 w-3.5" />
              <span className="font-mono text-[10px] uppercase tracking-wider">{s.label}</span>
            </div>
            <p className="mt-2 text-2xl font-semibold text-white">{s.value}</p>
          </GlassCard>
        ))}
      </div>

      {/* ---- launcher ---- */}
      <GlassCard>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Radar className="h-4 w-4 text-accent-soft" />
            <h3 className="text-sm font-semibold text-white">Discovery runs</h3>
            <span className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">
              {runs.filter((r) => r.status === "running" || r.status === "queued").length} active
            </span>
          </div>
          <div className="flex gap-2">
            <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => load()}>
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </GlowButton>
            <GlowButton className="px-3 py-1.5 text-xs" onClick={() => setShowLauncher(!showLauncher)}>
              <Sparkles className="h-3.5 w-3.5" /> New discovery
            </GlowButton>
          </div>
        </div>

        <AnimatePresence>
          {showLauncher && (
            <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }}
                        exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
              {sources && !sources.licensed && (
                <div className="mt-4 flex items-start gap-3 rounded-xl border border-cyan-500/30 bg-cyan-500/5 px-4 py-3">
                  <Radar className="mt-0.5 h-4 w-4 shrink-0 text-cyan-300" />
                  <div className="text-xs leading-relaxed text-cyan-200/80">
                    <b>Autonomous mode.</b> The agents will hunt the public web directly — search for
                    companies matching your ICP, scan their sites for contacts &amp; need signals.
                    For richer contacts (verified emails, direct dials) vault an <b>Apollo.io</b> or{" "}
                    <b>People Data Labs</b> key under{" "}
                    <a href="/dashboard/integrations" className="underline underline-offset-2">Integrations → Data providers</a>,
                    or paste known target sites below for precision.
                  </div>
                </div>
              )}
              <div className="mt-4 grid gap-3 rounded-xl border border-hairline bg-white/[0.02] p-4 sm:grid-cols-2">
                {/* ---- URL analyzer ---- */}
                <div className="sm:col-span-2 rounded-xl border border-cyan-500/25 bg-cyan-500/5 p-4">
                  <label className="mb-1 flex items-center gap-2 font-mono text-[10px] uppercase tracking-wider text-cyan-300">
                    <Globe2 className="h-3.5 w-3.5" /> Analyze a product URL — agents derive the offer &amp; ICP
                  </label>
                  <div className="flex gap-2">
                    <Input value={analyzeUrl} onChange={(e) => setAnalyzeUrl(e.target.value)}
                           placeholder="https://yourapp.com — or http://localhost:3000 for a local app" className="flex-1" />
                    <GlowButton className="px-4 py-2 text-xs" disabled={analyzing || !analyzeUrl.trim()} onClick={analyze}>
                      {analyzing ? "Analyzing…" : "Analyze"}
                    </GlowButton>
                  </div>
                  <Textarea rows={3} className="mt-2" value={analyzeNotes}
                            onChange={(e) => setAnalyzeNotes(e.target.value)}
                            placeholder="Private/localhost app or login-gated? Paste everything the agent can't see — features, pricing, target market, screenshots' text, credentials notes…" />
                  {analyzed && (
                    <p className={`mt-2 rounded-lg border px-3 py-2 text-[11px] leading-relaxed ${analyzed.needs_manual ? "border-amber-500/40 bg-amber-500/10 text-amber-200" : "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"}`}>
                      {analyzed.summary || analyzed.reason}
                    </p>
                  )}
                </div>
                <div className="sm:col-span-2">
                  <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">What are you offering?</label>
                  <Textarea rows={2} value={form.offer_context} onChange={(e) => setForm({ ...form, offer_context: e.target.value })}
                    placeholder="e.g. CogniReach AI — autonomous outreach that finds verified business gaps and writes 1:1 pitches, for agencies and B2B sales teams." />
                  <p className="mt-1 text-[11px] text-zinc-600">This drives the invitation letters — write it the way you'd explain your product to a friend.</p>
                </div>
                <div>
                  <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">Run name</label>
                  <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Agencies — October push" />
                </div>
                <div>
                  <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">Target roles (comma-separated)</label>
                  <Input value={form.roles} onChange={(e) => setForm({ ...form, roles: e.target.value })} />
                </div>
                <div>
                  <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">Industries</label>
                  <Input value={form.industries} onChange={(e) => setForm({ ...form, industries: e.target.value })} />
                </div>
                <div>
                  <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">Geographies</label>
                  <Input value={form.geographies} onChange={(e) => setForm({ ...form, geographies: e.target.value })} />
                </div>
                <div>
                  <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">Keywords</label>
                  <Input value={form.keywords} onChange={(e) => setForm({ ...form, keywords: e.target.value })} placeholder="e.g. outbound, lead generation" />
                </div>
                <div>
                  <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">Extra need-signals to scan</label>
                  <Input value={form.need_terms} onChange={(e) => setForm({ ...form, need_terms: e.target.value })} placeholder="e.g. hiring SDR, growing sales team" />
                </div>
                <div className="sm:col-span-2">
                  <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">
                    Target company websites — one per line <span className="normal-case text-emerald-400">(optional — precision targeting; scanned first)</span>
                  </label>
                  <Textarea rows={3} value={form.seed_domains} onChange={(e) => setForm({ ...form, seed_domains: e.target.value })}
                    placeholder={"acme-agency.com\nbrightpathconsulting.com\nhttps://www.nimbusmedia.io"} />
                  <p className="mt-1 text-[11px] text-zinc-600">
                    Leave empty and the agents hunt the public web for ICP-fit companies on their own.
                  </p>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">Size min</label>
                    <Input value={form.size_min} onChange={(e) => setForm({ ...form, size_min: e.target.value })} placeholder="1" />
                  </div>
                  <div>
                    <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">Size max</label>
                    <Input value={form.size_max} onChange={(e) => setForm({ ...form, size_max: e.target.value })} placeholder="200" />
                  </div>
                  <div>
                    <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-zinc-500">Max results</label>
                    <Input value={form.max_results} onChange={(e) => setForm({ ...form, max_results: e.target.value })} />
                  </div>
                </div>
                <div className="flex items-end">
                  <GlowButton className="px-4 py-2 text-xs" disabled={busy === "launch"} onClick={launch}>
                    <Radar className="h-3.5 w-3.5" /> {busy === "launch" ? "Launching…" : "Launch scout"}
                  </GlowButton>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {runs.length > 0 && (
          <div className="mt-4 space-y-1.5">
            {runs.slice(0, 5).map((r) => (
              <div key={r.id} className="flex flex-wrap items-center gap-3 rounded-lg border border-hairline bg-white/[0.02] px-3 py-2 text-xs">
                <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider ${RUN_BADGE[r.status] ?? RUN_BADGE.queued}`}>
                  {r.status}
                </span>
                <span className="text-zinc-200">{r.name}</span>
                <span className="font-mono text-[10px] text-zinc-500">
                  {r.provider ?? "auto"} · {r.found} found · {r.scored} scored · {relTime(r.created_at)}
                </span>
                {r.error && <span className="truncate text-[11px] text-red-300">{r.error}</span>}
              </div>
            ))}
          </div>
        )}
      </GlassCard>

      {notice && (
        <div className="flex items-center justify-between rounded-xl border border-cyan-500/30 bg-cyan-500/10 px-4 py-2.5 text-xs text-cyan-200">
          {notice}
          <button onClick={() => setNotice("")}><X className="h-3.5 w-3.5" /></button>
        </div>
      )}

      {/* ---- table ---- */}
      <GlassCard>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <div className="relative min-w-56 flex-1">
            <Input className="pl-3" placeholder="Search name, company, title…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <Select className="w-44" value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUS_FILTERS.map((s) => <option key={s} value={s}>{s === "all" ? "All statuses" : s.replace(/_/g, " ")}</option>)}
          </Select>
          <Select className="w-36" value={String(minScore)} onChange={(e) => setMinScore(parseInt(e.target.value, 10))}>
            <option value="0">Any need score</option>
            <option value="40">Need ≥ 40</option>
            <option value="60">Need ≥ 60</option>
            <option value="80">Need ≥ 80</option>
          </Select>
        </div>

        {/* bulk action bar */}
        <AnimatePresence>
          {selected.size > 0 && (
            <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }}
                        className="mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-accent/30 bg-accent/10 px-4 py-2.5">
              <span className="text-xs font-medium text-accent-soft">{selected.size} selected</span>
              <GlowButton variant="ghost" className="px-3 py-1 text-xs" disabled={busy !== null} onClick={() => bulk("shortlist")}>
                <Check className="h-3.5 w-3.5" /> Shortlist
              </GlowButton>
              <GlowButton className="px-3 py-1 text-xs" disabled={busy !== null || drafting.size > 0} onClick={() => bulk("draft")}>
                <Sparkles className={busy === "draft" || drafting.size > 0 ? "h-3.5 w-3.5 animate-pulse" : "h-3.5 w-3.5"} />
                {busy === "draft" ? "Queuing…" : drafting.size > 0 ? `Drafting ${drafting.size}…` : "Draft invitations"}
              </GlowButton>
              <GlowButton className="px-3 py-1 text-xs" disabled={busy !== null} onClick={() => bulk("send")}>
                <Send className="h-3.5 w-3.5" /> {busy === "send" ? "Sending…" : "Send invitations"}
              </GlowButton>
              <GlowButton variant="ghost" className="px-3 py-1 text-xs" disabled={busy !== null} onClick={() => bulk("decline")}>
                <Trash2 className="h-3.5 w-3.5" /> Discard
              </GlowButton>
            </motion.div>
          )}
        </AnimatePresence>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-hairline font-mono text-[10px] uppercase tracking-wider text-zinc-500">
                <th className="w-8 pb-2 pr-2">
                  <input type="checkbox" className="accent-violet-500" checked={filtered.length > 0 && selected.size === filtered.length} onChange={toggleAll} />
                </th>
                <th className="pb-2 pr-4">Prospect</th>
                <th className="pb-2 pr-4">Company</th>
                <th className="pb-2 pr-4">Need</th>
                <th className="pb-2 pr-4">Fit</th>
                <th className="pb-2 pr-4">Why they need it</th>
                <th className="pb-2 pr-4">Status</th>
                <th className="pb-2">Found</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((p, i) => (
                <motion.tr key={p.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.015 }}
                           className="cursor-pointer border-b border-hairline/50 text-zinc-300 transition hover:bg-accent/[0.06]"
                           onClick={() => openDrawer(p)}>
                  <td className="py-3 pr-2" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" className="accent-violet-500" checked={selected.has(p.id)} onChange={() => toggle(p.id)} />
                  </td>
                  <td className="py-3 pr-4">
                    <p className="font-medium text-white">{[p.first_name, p.last_name].filter(Boolean).join(" ") || p.company_name || "—"}</p>
                    <p className="font-mono text-[10px] text-zinc-500">{p.title || p.corporate_email || p.linkedin_url || "no published contact"}</p>
                  </td>
                  <td className="py-3 pr-4">
                    <p>{p.company_name || "—"}</p>
                    <p className="font-mono text-[10px] text-zinc-500">{p.company_domain}</p>
                    {p.corporate_email && (
                      <p className="font-mono text-[10px] text-cyan-300">{p.corporate_email}</p>
                    )}
                    {p.phone && (
                      <p className="font-mono text-[10px] text-zinc-500">{p.phone}</p>
                    )}
                  </td>
                  <td className="py-3 pr-4">
                    <span className={`font-mono text-sm font-semibold ${scoreTone(p.need_score)}`}>{p.need_score}</span>
                  </td>
                  <td className="py-3 pr-4">
                    <span className={`font-mono text-xs ${scoreTone(p.fit_score)}`}>{p.fit_score}</span>
                  </td>
                  <td className="max-w-56 py-3 pr-4">
                    <div className="flex flex-wrap gap-1">
                      {p.need_signals.slice(0, 3).map((s, j) => (
                        <span key={j} className={`rounded-md border px-1.5 py-0.5 font-mono text-[9px] ${s.top ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300" : "border-hairline bg-white/[0.03] text-zinc-400"}`}>
                          {s.label}
                        </span>
                      ))}
                      {p.need_signals.length > 3 && (
                        <span className="font-mono text-[9px] text-zinc-500">+{p.need_signals.length - 3}</span>
                      )}
                    </div>
                  </td>
                  <td className="py-3 pr-4"><ProspectStatusBadge status={p.status} /></td>
                  <td className="py-3 font-mono text-[11px] text-zinc-500">{relTime(p.created_at)}</td>
                </motion.tr>
              ))}
            </tbody>
          </table>
          {filtered.length === 0 && (
            <div className="py-14 text-center">
              <Users className="mx-auto h-8 w-8 text-zinc-600" />
              <p className="mt-3 text-sm text-zinc-300">No prospects discovered yet</p>
              <p className="mt-1 text-xs text-zinc-500">
                Launch a discovery run — agents scan licensed data sources and score live need signals on every company.
              </p>
              <GlowButton variant="ghost" className="mt-4 px-4 py-1.5 text-xs" onClick={() => setShowLauncher(true)}>
                <Radar className="h-3.5 w-3.5" /> Launch your first scout
              </GlowButton>
            </div>
          )}
        </div>
      </GlassCard>

      {/* ---- detail / invite drawer ---- */}
      <AnimatePresence>
        {open && (
          <>
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
                        className="fixed inset-x-0 bottom-0 top-14 z-40 bg-black/60 backdrop-blur-sm"
                        onClick={() => setOpen(null)} />
            <motion.aside initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }}
                          transition={{ type: "spring", damping: 30, stiffness: 300 }}
                          className="fixed bottom-0 right-0 top-14 z-50 w-full max-w-xl overflow-y-auto border-l border-hairline bg-obsidian/95 p-6 backdrop-blur-2xl">
              <div className="flex items-start justify-between">
                <div>
                  <h2 className="text-xl font-semibold">{[open.first_name, open.last_name].filter(Boolean).join(" ") || open.company_name || "Prospect"}</h2>
                  <p className="text-sm text-zinc-400">{[open.title, open.company_name].filter(Boolean).join(" · ") || "—"}</p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <ProspectStatusBadge status={open.status} />
                    <Badge tone="green">need {open.need_score}</Badge>
                    <Badge tone="cyan">fit {open.fit_score}</Badge>
                    {open.lead_status && <Badge tone="amber">lead: {open.lead_status}</Badge>}
                  </div>
                </div>
                <button onClick={() => setOpen(null)} className="rounded-lg border border-hairline p-2 text-zinc-400 hover:bg-white/5">
                  <X className="h-4 w-4" />
                </button>
              </div>

              {/* recipient / contact */}
              <div className="mt-5 rounded-xl border border-hairline bg-white/[0.02] p-4">
                <div className="flex items-center justify-between">
                  <p className="font-mono text-[10px] uppercase tracking-widest text-zinc-500">Send to</p>
                  <div className="flex gap-1.5">
                    {open.company_domain && open.status !== "invited" && (
                      <GlowButton variant="ghost" className="px-2.5 py-1 text-[11px]" disabled={busy === "find-contact"}
                                  onClick={async () => {
                                    setBusy("find-contact");
                                    setNotice(`Agent is hunting contacts on ${open.company_domain} — cached results load instantly.`);
                                    try {
                                      const upd = await api.findProspectContact(open.id);
                                      setOpen(upd);
                                      setEditEmail(upd.corporate_email ?? ""); setEditLinkedin(upd.linkedin_url ?? "");
                                      setEditFirst(upd.first_name ?? ""); setEditLast(upd.last_name ?? "");
                                      setEditPhone(upd.phone ?? "");
                                      setContactDirty(false);
                                      setNotice(upd.corporate_email || upd.linkedin_url
                                        ? `Found ${upd.corporate_email || upd.linkedin_url} — review and send.`
                                        : "Nothing published anywhere — add the recipient's email manually.");
                                      await load();
                                    } catch (e) {
                                      setNotice(e instanceof Error ? e.message : "Contact hunt failed — try again.");
                                    } finally { setBusy(null); }
                                  }}>
                        <Sparkles className={busy === "find-contact" ? "h-3 w-3 animate-pulse" : "h-3 w-3"} />
                        {busy === "find-contact" ? "Hunting…" : open.contact_hunted_at ? "Re-hunt" : "Find contact"}
                      </GlowButton>
                    )}
                    {contactDirty && open.status !== "invited" && (
                      <GlowButton variant="ghost" className="px-2.5 py-1 text-[11px]" onClick={saveContact}>Save recipient</GlowButton>
                    )}
                  </div>
                </div>
                <div className="mt-2 grid gap-2 sm:grid-cols-2">
                  <Input value={editEmail} onChange={(e) => { setEditEmail(e.target.value); setContactDirty(true); }}
                         placeholder="name@company.com" className="text-xs" disabled={open.status === "invited"} />
                  <Input value={editLinkedin} onChange={(e) => { setEditLinkedin(e.target.value); setContactDirty(true); }}
                         placeholder="https://linkedin.com/in/…" className="text-xs" disabled={open.status === "invited"} />
                  <Input value={editFirst} onChange={(e) => { setEditFirst(e.target.value); setContactDirty(true); }}
                         placeholder="First name" className="text-xs" disabled={open.status === "invited"} />
                  <Input value={editLast} onChange={(e) => { setEditLast(e.target.value); setContactDirty(true); }}
                         placeholder="Last name" className="text-xs" disabled={open.status === "invited"} />
                  <Input value={editPhone} onChange={(e) => { setEditPhone(e.target.value); setContactDirty(true); }}
                         placeholder="Phone / mobile" className="text-xs" disabled={open.status === "invited"} />
                </div>
                {open.corporate_email ? (
                  <p className="mt-2 text-[11px] text-zinc-500">
                    Invitation goes to <span className="font-medium text-zinc-200">{open.corporate_email}</span>
                    {open.linkedin_url && " · LinkedIn profile on file"}
                    {open.phone && <span className="text-zinc-400"> · {open.phone}</span>}
                    {open.title === "Guessed email — verify before send" && (
                      <span className="text-amber-300"> — pattern guess, verify before sending</span>
                    )}
                  </p>
                ) : (
                  <p className="mt-2 text-[11px] text-amber-300">
                    {open.company_name || "This company"} published no contact — paste an email address to enable sending.
                    {open.contact_hunted_at && ` Agent already hunted ${relTime(open.contact_hunted_at)}.`}
                  </p>
                )}
              </div>

              {/* scout reasoning */}
              {open.need_reasoning && (
                <p className="mt-5 rounded-xl border border-accent/20 bg-accent/5 p-3.5 text-[13px] italic leading-relaxed text-zinc-300">
                  “{open.need_reasoning}”
                </p>
              )}

              {/* signals */}
              <div className="mt-6 space-y-2">
                <p className="font-mono text-[10px] uppercase tracking-widest text-zinc-500">Detected need signals</p>
                {open.need_signals.map((s, i) => (
                  <div key={i} className={`rounded-xl border p-3 ${s.top ? "border-emerald-500/30 bg-emerald-500/5" : "border-hairline bg-white/[0.02]"}`}>
                    <div className="flex items-center justify-between">
                      <p className="text-xs font-medium text-zinc-200">{s.label}</p>
                      {s.weight != null && <span className="font-mono text-[10px] text-zinc-500">+{s.weight}</span>}
                    </div>
                    <p className="mt-0.5 text-[11px] text-zinc-500">{s.detail}</p>
                    {s.evidence && (
                      <p className="mt-1.5 border-l-2 border-accent/40 pl-2 font-mono text-[10px] italic text-zinc-600">
                        “{s.evidence.slice(0, 160)}”
                      </p>
                    )}
                  </div>
                ))}
                {open.need_signals.length === 0 && (
                  <p className="text-xs text-zinc-500">Scoring in progress — signals appear after the site scan.</p>
                )}
              </div>

              {/* invite letter */}
              <div className="mt-6 space-y-3">
                <div className="flex items-center justify-between">
                  <p className="font-mono text-[10px] uppercase tracking-widest text-zinc-500">Invitation letter</p>
                  {open.status !== "invited" && open.status !== "declined" && (
                    <GlowButton variant="ghost" className="px-2.5 py-1 text-[11px]" disabled={busy === "redraft" || drafting.has(open.id)}
                                onClick={async () => {
                                  setBusy("redraft");
                                  try {
                                    await api.redraftInvite(open.id);
                                    setOpen((o) => (o ? { ...o, invite_body: "" } : o));
                                    setNotice("Redrafting — the new letter appears here when ready.");
                                    watchDrafts([open.id]);
                                  } finally { setBusy(null); }
                                }}>
                      <RefreshCw className={busy === "redraft" || drafting.has(open.id) ? "h-3 w-3 animate-spin" : "h-3 w-3"} /> {drafting.has(open.id) ? "Drafting…" : "Redraft"}
                    </GlowButton>
                  )}
                </div>
                {open.invite_body || open.status === "invite_drafted" ? (
                  <div className="space-y-2">
                    <Input value={editSubject} onChange={(e) => setEditSubject(e.target.value)}
                           placeholder="Subject" className="font-mono text-xs" disabled={open.status === "invited"} />
                    <Textarea rows={10} value={editBody} onChange={(e) => setEditBody(e.target.value)}
                              className="text-[13px] leading-relaxed" disabled={open.status === "invited"} />
                    {open.status === "invite_drafted" && (
                      <div className="flex gap-2">
                        <GlowButton className="px-3 py-1.5 text-xs" onClick={saveInvite}><Pencil className="h-3.5 w-3.5" /> Save</GlowButton>
                        <GlowButton className="px-3 py-1.5 text-xs" disabled={busy === "send-one" || !open.corporate_email}
                                    onClick={async () => { setBusy("send-one"); try { await saveInvite(); await api.sendInvites([open.id]); setNotice("Invitation queued for send."); await load(); setOpen({ ...open, status: "invited" }); } finally { setBusy(null); } }}>
                          <Send className="h-3.5 w-3.5" /> {busy === "send-one" ? "Sending…" : "Send invitation"}
                        </GlowButton>
                      </div>
                    )}
                    {open.status === "invite_drafted" && !open.corporate_email && (
                      <p className="text-[11px] text-amber-300">This letter is ready — add the recipient's email above to enable sending.</p>
                    )}
                    {open.status === "invited" && (
                      <p className="text-[11px] text-zinc-500">Sent {open.invited_at ? relTime(open.invited_at) : ""} — the lead lives in Lead Intelligence now; replies land in the Reply Inbox.</p>
                    )}
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-hairline p-5 text-center">
                    <p className="text-xs text-zinc-500">No letter yet — the agent writes one grounded in the signals above.</p>
                    {open.status !== "invited" && open.status !== "declined" && (
                      <>
                        <GlowButton variant="ghost" className="mt-3 px-3 py-1.5 text-xs" disabled={busy === "draft-one" || drafting.has(open.id)}
                                    onClick={async () => {
                                      setBusy("draft-one");
                                      try {
                                        await api.draftInvites([open.id]);
                                        setNotice("Agent is writing the invitation — it appears here the moment it's ready.");
                                        watchDrafts([open.id]);
                                      } catch (e) {
                                        setNotice(e instanceof Error ? e.message : "Couldn't start drafting — try again.");
                                      } finally { setBusy(null); }
                                    }}>
                          <Sparkles className={busy === "draft-one" || drafting.has(open.id) ? "h-3.5 w-3.5 animate-pulse" : "h-3.5 w-3.5"} />
                          {drafting.has(open.id) ? "Drafting…" : "Draft invitation"}
                        </GlowButton>
                        {drafting.has(open.id) && (
                          <p className="mt-2 text-[11px] text-cyan-300">The agent is writing — this box fills in automatically.</p>
                        )}
                      </>
                    )}
                  </div>
                )}
              </div>

              <div className="mt-6 flex items-center gap-3">
                {open.linkedin_url && (
                  <a href={open.linkedin_url} target="_blank" rel="noreferrer"
                     className="inline-flex items-center gap-1.5 text-xs text-accent-soft hover:underline">
                    <ExternalLink className="h-3.5 w-3.5" /> LinkedIn profile
                  </a>
                )}
                {open.status !== "invited" && (
                  <button className="ml-auto inline-flex items-center gap-1.5 text-xs text-red-400/80 hover:text-red-300"
                          onClick={async () => { await api.deleteProspect(open.id); setOpen(null); load(); }}>
                    <Trash2 className="h-3.5 w-3.5" /> Remove
                  </button>
                )}
              </div>
            </motion.aside>
          </>
        )}
      </AnimatePresence>
    </div>
  );
}
