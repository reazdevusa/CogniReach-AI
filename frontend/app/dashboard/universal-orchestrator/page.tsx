"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  BookOpen, Building2, Calendar, CalendarPlus, CheckCircle2, Copy,
  ExternalLink, Globe, Loader2, MailPlus, Rocket, Search, Send,
  Terminal, User, Wand2, X,
} from "lucide-react";
import { api } from "@/lib/api";
import type { BookedMeeting, TargetMatch, UniversalPipeline } from "@/lib/types";
import { GlassCard, GlowButton, Input, SectionTitle, Textarea } from "@/components/ui";
import { relTime } from "@/lib/utils";

const PILLS = [
  { label: "Raise funding", prompt: "Find pre-seed VCs for my app" },
  { label: "Hire engineers", prompt: "Hire senior React Native developers" },
  { label: "Find buyers", prompt: "Find B2B enterprise buyers for my product" },
  { label: "Sell an asset", prompt: "Find buyers for my SaaS marketplace listing" },
];

const STATUS_STYLE: Record<string, string> = {
  pending: "border-zinc-600 bg-zinc-800/40 text-zinc-400",
  sent: "border-cyan-500/40 bg-cyan-500/10 text-cyan-300",
  replied: "border-amber-500/40 bg-amber-500/10 text-amber-300",
  booked: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  failed: "border-red-500/40 bg-red-500/10 text-red-400",
  suppressed: "border-zinc-700 bg-zinc-800/50 text-zinc-500",
};

const TYPE_ICON: Record<string, typeof User> = {
  candidate: User, investor: Rocket, buyer: Building2, vendor: Building2,
};

interface Ev { step: string; detail: string; ts: string }

export default function UniversalOrchestratorPage() {
  const [prompt, setPrompt] = useState("");
  const [url, setUrl] = useState("");
  const [calToken, setCalToken] = useState("");
  const [events, setEvents] = useState<Ev[]>([]);
  const [matches, setMatches] = useState<TargetMatch[]>([]);
  const [meets, setMeets] = useState<BookedMeeting[]>([]);
  const [pipe, setPipe] = useState<UniversalPipeline | null>(null);
  const [tab, setTab] = useState<"targets" | "meetings">("targets");
  const [busy, setBusy] = useState(false);
  const [taskId, setTaskId] = useState<string | null>(null);
  const [pitchFor, setPitchFor] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [acting, setActing] = useState<string | null>(null);
  const [cardErr, setCardErr] = useState<Record<string, string>>({});
  const esRef = useRef<EventSource | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const tickRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const seenRef = useRef(0);
  const doneRef = useRef(false);
  const termRef = useRef<HTMLDivElement | null>(null);

  const loadMeta = useCallback(async () => {
    const [p, m] = await Promise.all([api.universalPipeline(), api.universalMeetings()]);
    setPipe(p); setMeets(m);
  }, []);
  useEffect(() => () => { stopWatchers(); }, []);
  useEffect(() => { loadMeta(); }, [loadMeta]);
  useEffect(() => {
    termRef.current?.scrollTo({ top: termRef.current.scrollHeight, behavior: "smooth" });
  }, [events]);

  function stopWatchers() {
    esRef.current?.close(); esRef.current = null;
    if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; }
    if (tickRef.current) { clearInterval(tickRef.current); tickRef.current = null; }
  }

  /** Append only events we haven't shown yet — SSE and the status poller can
   * both deliver; the row's event list is the single source of truth. */
  function ingest(evs: Ev[]) {
    if (evs.length > seenRef.current) {
      const fresh = evs.slice(seenRef.current);
      seenRef.current = evs.length;
      setEvents((prev) => [...prev, ...fresh]);
    }
  }

  async function finish(id: string) {
    if (doneRef.current) return;
    doneRef.current = true;
    stopWatchers();
    setBusy(false);
    setMatches(await api.universalMatches(id));
    loadMeta();
  }

  /** Progress = SSE (fast path) + /status polling (reliable fallback — dev
   * proxies can buffer SSE, so polling is what guarantees the terminal
   * never sits silent while the worker is running). */
  function watch(id: string) {
    stopWatchers();
    seenRef.current = 0; doneRef.current = false; setElapsed(0);
    tickRef.current = setInterval(() => setElapsed((s) => s + 1), 1000);

    pollRef.current = setInterval(async () => {
      const st = await api.universalStatus(id);
      if (!st) return;
      ingest(st.progress_events || []);
      if (st.status !== "processing") await finish(id);
    }, 1500);

    try {
      const t = localStorage.getItem("cr_token");
      const es = new EventSource(
        `/api/backend/universal/${id}/stream${t ? `?token=${encodeURIComponent(t)}` : ""}`);
      esRef.current = es;
      es.onmessage = async (e) => {
        try {
          const ev = JSON.parse(e.data) as Ev;
          setEvents((prev) => [...prev, ev]); seenRef.current += 1;
          if (ev.step === "done" || ev.step === "error") await finish(id);
        } catch { /* malformed */ }
      };
      es.onerror = () => { es.close(); esRef.current = null; /* poller keeps going */ };
    } catch { /* EventSource unsupported — polling covers it */ }
  }

  async function run(text?: string) {
    const p = (text ?? prompt).trim();
    if (p.length < 4 || busy) return;
    setBusy(true); setEvents([]); setMatches([]); setTab("targets");
    try {
      const r = await api.universalExecute({
        prompt: p,
        project_url: url.trim() || undefined,
        calendar_token: calToken.trim() || undefined,
      });
      setTaskId(r.task_id);
      watch(r.task_id);
    } catch (e) {
      setEvents([{ step: "error", detail: e instanceof Error ? e.message : "Failed", ts: "" }]);
      setBusy(false);
    }
  }

  const pct = (s: number) => Math.round(s * 100);

  const upd = (m: TargetMatch) =>
    setMatches((prev) => prev.map((x) => (x.id === m.id ? m : x)));

  async function act(m: TargetMatch, kind: "send" | "hunt" | "book") {
    setActing(`${m.id}:${kind}`);
    setCardErr((prev) => ({ ...prev, [m.id]: "" }));
    try {
      if (kind === "send") upd(await api.universalSend(m.id));
      else if (kind === "hunt") upd(await api.universalHunt(m.id));
      else {
        await api.universalBook(m.id);
        upd({ ...m, outreach_status: "booked" });
        loadMeta();
      }
    } catch (e) {
      setCardErr((prev) => ({
        ...prev, [m.id]: e instanceof Error ? e.message : "Action failed",
      }));
    } finally {
      setActing(null);
    }
  }

  /** mailto: fallback — always works, even with no connected mailbox. */
  function mailto(m: TargetMatch): string {
    const parts = (m.pitch_text || "").split(/\n\n/);
    const subject = (parts[0] || "").replace(/^Subject:\s*/i, "").trim()
      || "Quick intro";
    // mailto URLs get unreliable past ~2000 chars in some clients —
    // keep the whole pitch under that ceiling.
    const body = (parts.slice(1).join("\n\n") || m.pitch_text || "")
      .slice(0, 1600);
    return `mailto:${m.entity_email}?subject=${encodeURIComponent(subject)}`
      + `&body=${encodeURIComponent(body)}`;
  }

  return (
    <div className="space-y-6">
      <SectionTitle eyebrow="Universal Engine" title="Autonomous growth orchestrator"
        sub="Give it a URL or a plain-language goal — it profiles your product, finds targets, sends outreach, and books interested replies into your calendar." />

      {/* Input */}
      <GlassCard className="p-6">
        <div className="mb-3 flex flex-wrap gap-2">
          {PILLS.map((p) => (
            <button key={p.label} onClick={() => setPrompt(p.prompt)}
              className="rounded-full border border-zinc-700 px-3 py-1 text-xs text-zinc-400 transition hover:border-accent/50 hover:text-accent-soft">
              {p.label}
            </button>
          ))}
        </div>
        <div className="space-y-3">
          <div className="relative">
            <Globe className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-600" />
            <Input value={url} onChange={(e) => setUrl(e.target.value)}
              placeholder="Paste your product or company URL — e.g. https://yourproduct.com (optional)"
              name="universal_project_url" autoComplete="off"
              className="pl-8" />
          </div>
          <Textarea rows={3} value={prompt} onChange={(e) => setPrompt(e.target.value)}
            placeholder={'e.g. "Find pre-seed VCs for my app" · "Hire senior React Native developers" · "Find B2B enterprise buyers"'}
            onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) run(); }} />
          <details className="text-xs text-zinc-500">
            <summary className="cursor-pointer hover:text-zinc-300">
              <Calendar className="mr-1 inline h-3 w-3" /> Calendar connection (optional — enables auto-booking)
            </summary>
            <Input value={calToken} onChange={(e) => setCalToken(e.target.value)}
              placeholder="OAuth access token — not your Google password"
              name="calendar_oauth_token" autoComplete="new-password"
              className="mt-2" type="password" />
            <p className="mt-1.5 leading-snug">
              Not a password — an OAuth access token with scope{" "}
              <code className="rounded bg-white/5 px-1">calendar.events</code>.
              Generate one at <span className="text-zinc-400">developers.google.com/oauthplayground</span>.
              Skip this to run without auto-booking.
            </p>
          </details>
          <div className="flex items-center justify-between">
            <span className="text-[10px] text-zinc-600">Ctrl+Enter to run</span>
            <GlowButton onClick={() => run()} disabled={busy || prompt.trim().length < 4}
              title={!busy && prompt.trim().length < 4
                     ? "Describe your goal in the box above first"
                     : "Run the engine"}>
              {busy
                ? <><Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> Engine running…</>
                : <><Rocket className="mr-1.5 h-3.5 w-3.5" /> Execute</>}
            </GlowButton>
          </div>
        </div>
      </GlassCard>

      {/* Pipeline summary */}
      {pipe && (pipe.targets > 0 || pipe.meetings_booked > 0) && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            ["Targets", pipe.targets], ["Sent", pipe.by_status.sent ?? 0],
            ["Replied", pipe.by_status.replied ?? 0], ["Booked", pipe.meetings_booked],
          ].map(([label, v]) => (
            <GlassCard key={label as string} className="p-4 text-center">
              <p className="font-mono text-2xl text-zinc-100">{v as number}</p>
              <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">{label}</p>
            </GlassCard>
          ))}
        </div>
      )}

      {/* Live terminal */}
      {(events.length > 0 || busy) && (
        <GlassCard className="p-0">
          <div className="flex items-center gap-2 border-b border-zinc-800/60 px-4 py-2.5">
            <Terminal className="h-3.5 w-3.5 text-accent-soft" />
            <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-400">
              Profiler · Searcher · Pitcher · Booker</span>
          </div>
          <div ref={termRef} className="max-h-64 space-y-1 overflow-y-auto p-4 font-mono text-xs">
            {events.map((ev, i) => (
              <div key={i} className="flex items-start gap-2">
                <span className={
                  ev.step === "error" ? "text-red-400" :
                  ev.step === "done" ? "text-emerald-400" : "text-cyan-400"}>▸</span>
                <span className="text-zinc-500">[{ev.step}]</span>
                <span className="text-zinc-300">{ev.detail}</span>
              </div>
            ))}
            {busy && (
              <div className="flex items-center gap-2 text-zinc-500">
                <Loader2 className="h-3 w-3 animate-spin" />
                <span>
                  working… {elapsed}s elapsed
                  {elapsed >= 20 && events.length <= 1 && (
                    <span className="text-zinc-600">
                      {" "}— worker may be queued behind another run; you'll see steps appear as they're logged
                    </span>
                  )}
                </span>
              </div>
            )}
          </div>
        </GlassCard>
      )}

      {/* Tabs */}
      <div className="flex rounded-lg border border-zinc-800 bg-zinc-900/50 p-1 w-fit">
        {(["targets", "meetings"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)}
            className={`rounded-md px-4 py-1.5 text-xs font-medium uppercase tracking-wider transition ${
              tab === t ? "bg-accent/20 text-accent-soft" : "text-zinc-500 hover:text-zinc-300"}`}>
            {t === "targets" ? `Targets & Outreach (${matches.length || pipe?.targets || 0})`
                             : `Booked Meetings (${meets.length})`}
          </button>
        ))}
      </div>

      {tab === "targets" ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {matches.map((m, i) => {
            const Icon = TYPE_ICON[m.entity_type] || Building2;
            return (
              <motion.div key={m.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                transition={{ delay: i * 0.04 }}>
                <GlassCard className="flex h-full flex-col gap-3 p-5">
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-1.5 rounded-full border border-zinc-700 px-2 py-0.5 font-mono text-[10px] uppercase text-zinc-400">
                      <Icon className="h-3 w-3" /> {m.entity_type}
                    </span>
                    <div className="flex items-center gap-2">
                      <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${STATUS_STYLE[m.outreach_status]}`}>
                        {m.outreach_status}
                      </span>
                      <span className={`font-mono text-sm ${
                        pct(m.match_score) >= 70 ? "text-emerald-300" :
                        pct(m.match_score) >= 40 ? "text-cyan-300" : "text-zinc-400"}`}>
                        {pct(m.match_score)}%
                      </span>
                    </div>
                  </div>
                  <div>
                    <h3 className="font-medium text-zinc-100">{m.entity_name || "Target"}</h3>
                    <p className="text-xs text-zinc-500">
                      {m.entity_email || m.entity_domain || "no direct contact"}</p>
                  </div>
                  {m.reasoning && (
                    <p className="text-xs text-zinc-400">{m.reasoning}</p>
                  )}
                  <div className="mt-auto space-y-2 border-t border-zinc-800/60 pt-3">
                    {/* primary action */}
                    <div className="flex gap-2">
                      {!m.entity_email && m.entity_domain &&
                       ["pending", "failed"].includes(m.outreach_status) && (
                        <GlowButton className="flex-1 text-xs"
                          disabled={!!acting}
                          onClick={() => act(m, "hunt")}>
                          {acting === `${m.id}:hunt`
                            ? <Loader2 className="mr-1.5 h-3 w-3 animate-spin" />
                            : <Search className="mr-1.5 h-3 w-3" />}
                          {acting === `${m.id}:hunt` ? "Scanning domain…" : "Find email"}
                        </GlowButton>
                      )}
                      {m.entity_email &&
                       ["pending", "failed", "sent"].includes(m.outreach_status) && (
                        <GlowButton className="flex-1 text-xs"
                          disabled={!!acting}
                          onClick={() => act(m, "send")}>
                          {acting === `${m.id}:send`
                            ? <Loader2 className="mr-1.5 h-3 w-3 animate-spin" />
                            : <Send className="mr-1.5 h-3 w-3" />}
                          {m.outreach_status === "sent" ? "Resend pitch"
                            : m.outreach_status === "failed" ? "Retry send" : "Send pitch"}
                        </GlowButton>
                      )}
                      {m.entity_email &&
                       ["sent", "replied"].includes(m.outreach_status) && (
                        <GlowButton className="flex-1 text-xs"
                          disabled={!!acting}
                          onClick={() => act(m, "book")}>
                          {acting === `${m.id}:book`
                            ? <Loader2 className="mr-1.5 h-3 w-3 animate-spin" />
                            : <CalendarPlus className="mr-1.5 h-3 w-3" />}
                          Book call
                        </GlowButton>
                      )}
                      {m.outreach_status === "replied" && !m.entity_email && (
                        <p className="text-xs text-amber-300">Replied — find an email to book.</p>
                      )}
                      {m.outreach_status === "booked" && (
                        <p className="flex-1 text-center text-xs text-emerald-300">
                          ✓ Booked — see the Meetings tab for the Meet link
                        </p>
                      )}
                      {m.outreach_status === "suppressed" && (
                        <p className="flex-1 text-center text-xs text-zinc-500">
                          On your suppression list — skipped for compliance
                        </p>
                      )}
                    </div>
                    {/* secondary actions */}
                    <div className="flex gap-2">
                      {m.pitch_text && (
                        <button className="flex-1 rounded-lg border border-zinc-700 px-2 py-1.5 text-xs text-zinc-400 hover:border-zinc-500 hover:text-zinc-200"
                          onClick={() => setPitchFor(pitchFor === m.id ? null : m.id)}>
                          <MailPlus className="mr-1 inline h-3 w-3" />
                          {pitchFor === m.id ? "Hide pitch" : "View pitch"}
                        </button>
                      )}
                      {m.entity_email && (
                        <a href={mailto(m)}
                          className="flex-1 rounded-lg border border-zinc-700 px-2 py-1.5 text-center text-xs text-zinc-400 hover:border-zinc-500 hover:text-zinc-200">
                          <ExternalLink className="mr-1 inline h-3 w-3" /> Open in mail
                        </a>
                      )}
                      <button onClick={() => {
                          navigator.clipboard.writeText(m.pitch_text || m.entity_email || "");
                          setCopied(m.id); setTimeout(() => setCopied(null), 2000);
                        }}
                        className="rounded-lg border border-zinc-700 px-2.5 text-zinc-400 hover:text-zinc-200">
                        {copied === m.id ? <CheckCircle2 className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                      </button>
                    </div>
                    {cardErr[m.id] && (
                      <p className="text-xs text-red-400">{cardErr[m.id]}</p>
                    )}
                    {m.entity_email && m.entity_data?.email_source === "domain_scan" && (
                      <p className="text-[10px] text-zinc-600">
                        Email found via public-domain scan
                      </p>
                    )}
                  </div>
                  {pitchFor === m.id && m.pitch_text && (
                    <pre className="whitespace-pre-wrap rounded-lg border border-cyan-500/20 bg-cyan-500/5 p-3 font-sans text-xs text-zinc-300">
                      {m.pitch_text}
                    </pre>
                  )}
                </GlassCard>
              </motion.div>
            );
          })}
          {matches.length === 0 && !busy && (
            <GlassCard className="col-span-full py-14 text-center text-sm text-zinc-500">
              No targets yet — run the engine with a prompt or a product URL.
            </GlassCard>
          )}
        </div>
      ) : (
        <GlassCard>
          {meets.length === 0 ? (
            <p className="py-14 text-center text-sm text-zinc-500">
              No booked meetings yet — connect a Google Calendar token and the engine
              auto-books positive replies into your open slots.</p>
          ) : (
            <div className="divide-y divide-zinc-800/60">
              {meets.map((m) => (
                <div key={m.id} className="flex items-center gap-4 px-4 py-3">
                  <Calendar className="h-4 w-4 shrink-0 text-emerald-400" />
                  <div className="min-w-0 flex-1">
                    <p className="text-sm text-zinc-200">{m.prospect_email}</p>
                    <p className="text-xs text-zinc-500">
                      {m.meeting_time ? new Date(m.meeting_time).toLocaleString() : "unscheduled"}
                      {" · "}{m.provider.replace("_", " ")}</p>
                  </div>
                  {m.meeting_url && (
                    <a href={m.meeting_url} target="_blank" rel="noreferrer"
                      className="rounded-lg border border-emerald-500/40 px-3 py-1 text-xs text-emerald-300 hover:bg-emerald-500/10">
                      Join Meet
                    </a>
                  )}
                  <span className="rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] uppercase text-emerald-300">
                    {m.meeting_status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </GlassCard>
      )}

      {/* How it works */}
      <GlassCard className="p-4">
        <p className="flex items-center gap-2 text-xs text-zinc-500">
          <BookOpen className="h-3.5 w-3.5 text-accent-soft" />
          Pipeline: scrape your URL → extract ICP → classify intent → semantic-match
          targets across the moat + marketplace + your prospect pool → draft
          personalized pitches → dispatch via your mailbox (suppression-checked)
          → positive replies auto-book into your calendar.
        </p>
      </GlassCard>
    </div>
  );
}
