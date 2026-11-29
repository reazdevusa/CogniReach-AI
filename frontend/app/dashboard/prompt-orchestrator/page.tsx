"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowRightLeft, Briefcase, Building2, CheckCircle2, Copy, Download,
  Handshake, Loader2, MailPlus, Sparkles, Terminal, User, Wand2,
} from "lucide-react";
import { api } from "@/lib/api";
import type { IntentMatch, IntentPrompt } from "@/lib/types";
import { GlassCard, GlowButton, SectionTitle, Textarea } from "@/components/ui";

const PILLS = [
  { label: "Find Developers", prompt: "I need a senior React Native developer in NYC" },
  { label: "Get Startup Funding", prompt: "Looking for pre-seed investors for a fintech startup" },
  { label: "Find B2B Clients", prompt: "Find mid-size SaaS companies that need embedded analytics" },
  { label: "Source Vendors", prompt: "Find local supply chain vendors for hardware components" },
];

const INTENT_STYLE: Record<string, string> = {
  TALENT_ACQUISITION: "border-cyan-500/40 bg-cyan-500/10 text-cyan-300",
  FUNDING_INVESTMENT: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  VENDOR_PARTNERSHIP: "border-accent/40 bg-accent/10 text-accent-soft",
  CUSTOM_GROWTH_REQUEST: "border-amber-500/40 bg-amber-500/10 text-amber-300",
};

const TYPE_ICON: Record<string, typeof User> = {
  candidate: User, investor: Briefcase, vendor: Handshake, listing: Building2,
};

const ACTION_LABEL: Record<string, string> = {
  send_pitch: "Generate AI Pitch", book_call: "Connect", export_lead: "Export",
};

interface Ev { step: string; detail: string; ts: string }

export default function PromptOrchestratorPage() {
  const [prompt, setPrompt] = useState("");
  const [active, setActive] = useState<IntentPrompt | null>(null);
  const [events, setEvents] = useState<Ev[]>([]);
  const [matches, setMatches] = useState<IntentMatch[]>([]);
  const [history, setHistory] = useState<IntentPrompt[]>([]);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);
  const esRef = useRef<EventSource | null>(null);
  const termRef = useRef<HTMLDivElement | null>(null);

  const loadHistory = useCallback(async () => {
    const h = await api.intentPrompts();
    setHistory(h.items);
  }, []);
  useEffect(() => { loadHistory(); return () => esRef.current?.close(); }, [loadHistory]);

  useEffect(() => {
    termRef.current?.scrollTo({ top: termRef.current.scrollHeight, behavior: "smooth" });
  }, [events]);

  function startStream(promptId: string) {
    esRef.current?.close();
    const t = localStorage.getItem("cr_token");
    const es = new EventSource(
      `/api/backend/intent/${promptId}/stream${t ? `?token=${encodeURIComponent(t)}` : ""}`);
    esRef.current = es;
    es.onmessage = async (e) => {
      try {
        const ev = JSON.parse(e.data) as Ev;
        setEvents((prev) => [...prev, ev]);
        if (ev.step === "done" || ev.step === "error") {
          es.close();
          setBusy(false);
          const m = await api.intentMatches(promptId);
          setMatches(m);
          loadHistory();
        }
      } catch { /* malformed event */ }
    };
    es.onerror = () => { es.close(); setBusy(false); };
  }

  async function submit(text?: string) {
    const raw = (text ?? prompt).trim();
    if (raw.length < 4 || busy) return;
    setBusy(true); setMatches([]); setEvents([]);
    try {
      const p = await api.submitIntent(raw);
      setActive(p);
      setPrompt("");
      startStream(p.id);
    } catch (e) {
      setEvents([{ step: "error", detail: e instanceof Error ? e.message : "Submit failed", ts: "" }]);
      setBusy(false);
    }
  }

  async function act(m: IntentMatch) {
    const d = m.matched_entity_data;
    if (m.recommended_action === "export_lead" || !d.id) {
      const blob = new Blob([JSON.stringify(m, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `match-${(d.name || "entity").toString().slice(0, 30)}.json`;
      a.click();
      return;
    }
    if (m.matched_entity_type === "listing") {
      try { await api.inquireListing(d.id, m.match_reasoning || undefined); }
      catch { /* already inquired or unavailable */ }
      setCopied(m.id + ":connect"); setTimeout(() => setCopied(null), 2500);
      return;
    }
    // send_pitch / book_call → copy reasoning + summary as the pitch draft
    try {
      await navigator.clipboard.writeText(
        `Re: ${d.name}\n\n${m.match_reasoning || ""}\n\n${d.summary || ""}`);
      setCopied(m.id); setTimeout(() => setCopied(null), 2500);
    } catch { /* clipboard blocked */ }
  }

  const pct = (s: number) => Math.round(s * 100);

  return (
    <div className="space-y-6">
      <SectionTitle eyebrow="Prompt Orchestrator" title="Ask, and the engine acts"
        sub="Describe what your business needs in plain language — the agent classifies intent, searches the marketplace + intelligence moat, and returns ranked matches with 1-click actions." />

      {/* Input */}
      <GlassCard className="p-6">
        <div className="mb-3 flex flex-wrap gap-2">
          {PILLS.map((p) => (
            <button key={p.label} onClick={() => { setPrompt(p.prompt); }}
              className="rounded-full border border-zinc-700 px-3 py-1 text-xs text-zinc-400 transition hover:border-accent/50 hover:text-accent-soft">
              {p.label}
            </button>
          ))}
        </div>
        <Textarea rows={4} value={prompt} onChange={(e) => setPrompt(e.target.value)}
          placeholder={'e.g. "I need a senior React Native developer in NYC"\n"Looking for pre-seed investors for a fintech startup"\n"Find local supply chain vendors"'}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit(); }} />
        <div className="mt-3 flex items-center justify-between">
          <span className="text-[10px] text-zinc-600">Ctrl+Enter to run</span>
          <GlowButton onClick={() => submit()} disabled={busy || prompt.trim().length < 4}>
            {busy
              ? <><Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> Orchestrating…</>
              : <><Wand2 className="mr-1.5 h-3.5 w-3.5" /> Run orchestrator</>}
          </GlowButton>
        </div>
      </GlassCard>

      {/* Reasoning terminal */}
      {(events.length > 0 || busy) && (
        <GlassCard className="p-0">
          <div className="flex items-center gap-2 border-b border-zinc-800/60 px-4 py-2.5">
            <Terminal className="h-3.5 w-3.5 text-accent-soft" />
            <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-400">
              Agent reasoning</span>
            {active?.classified_intent && (
              <span className={`ml-auto rounded-full border px-2 py-0.5 font-mono text-[10px] ${INTENT_STYLE[active.classified_intent] ?? INTENT_STYLE.CUSTOM_GROWTH_REQUEST}`}>
                {active.classified_intent.replace(/_/g, " ")}
              </span>
            )}
          </div>
          <div ref={termRef} className="max-h-56 space-y-1 overflow-y-auto p-4 font-mono text-xs">
            <AnimatePresence initial={false}>
              {events.map((ev, i) => (
                <motion.div key={i} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }}
                  className="flex items-start gap-2">
                  <span className={
                    ev.step === "error" ? "text-red-400" :
                    ev.step === "done" ? "text-emerald-400" : "text-cyan-400"}>▸</span>
                  <span className="text-zinc-400">[{ev.step}]</span>
                  <span className="text-zinc-300">{ev.detail}</span>
                </motion.div>
              ))}
            </AnimatePresence>
            {busy && (
              <div className="flex items-center gap-2 text-zinc-500">
                <Loader2 className="h-3 w-3 animate-spin" /> thinking…
              </div>
            )}
          </div>
        </GlassCard>
      )}

      {/* Match grid */}
      {matches.length > 0 && (
        <div>
          <h2 className="mb-3 flex items-center gap-2 text-sm font-medium uppercase tracking-wider text-zinc-400">
            <Sparkles className="h-4 w-4 text-accent-soft" />
            {matches.length} ranked matches
          </h2>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {matches.map((m, i) => {
              const Icon = TYPE_ICON[m.matched_entity_type] || Building2;
              const d = m.matched_entity_data;
              return (
                <motion.div key={m.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: i * 0.05 }}>
                  <GlassCard className="flex h-full flex-col gap-3 p-5">
                    <div className="flex items-center justify-between">
                      <span className="flex items-center gap-1.5 rounded-full border border-zinc-700 px-2 py-0.5 font-mono text-[10px] uppercase text-zinc-400">
                        <Icon className="h-3 w-3" /> {m.matched_entity_type}
                      </span>
                      <span className={`font-mono text-sm ${
                        pct(m.match_score) >= 70 ? "text-emerald-300" :
                        pct(m.match_score) >= 40 ? "text-cyan-300" : "text-zinc-400"}`}>
                        {pct(m.match_score)}%
                      </span>
                    </div>
                    <div>
                      <h3 className="font-medium text-zinc-100">{d.name || "Match"}</h3>
                      {d.domain && <p className="text-xs text-zinc-500">{d.domain}</p>}
                    </div>
                    {d.summary && (
                      <p className="line-clamp-3 text-sm text-zinc-400">{d.summary}</p>
                    )}
                    {m.match_reasoning && (
                      <p className="rounded-lg border border-accent/15 bg-accent/5 p-2.5 text-xs text-zinc-300">
                        {m.match_reasoning}
                      </p>
                    )}
                    <div className="mt-auto flex gap-2 border-t border-zinc-800/60 pt-3">
                      <GlowButton className="flex-1 text-xs" onClick={() => act(m)}>
                        {copied === m.id || copied === m.id + ":connect"
                          ? <><CheckCircle2 className="mr-1.5 h-3 w-3" /> Done</>
                          : m.recommended_action === "export_lead"
                            ? <><Download className="mr-1.5 h-3 w-3" /> Export</>
                            : m.recommended_action === "book_call"
                              ? <><ArrowRightLeft className="mr-1.5 h-3 w-3" /> Connect</>
                              : <><MailPlus className="mr-1.5 h-3 w-3" /> {ACTION_LABEL[m.recommended_action || ""] || "Action"}</>}
                      </GlowButton>
                      <button onClick={() => {
                          navigator.clipboard.writeText(JSON.stringify(m.matched_entity_data));
                          setCopied(m.id + ":copy"); setTimeout(() => setCopied(null), 2000);
                        }}
                        className="rounded-lg border border-zinc-700 px-2.5 text-zinc-400 transition hover:text-zinc-200">
                        {copied === m.id + ":copy" ? <CheckCircle2 className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                      </button>
                    </div>
                  </GlassCard>
                </motion.div>
              );
            })}
          </div>
        </div>
      )}

      {/* Recent prompts */}
      {history.length > 0 && (
        <GlassCard>
          <p className="border-b border-zinc-800/60 px-4 py-2.5 font-mono text-[11px] uppercase tracking-wider text-zinc-500">
            Recent requests</p>
          <div className="divide-y divide-zinc-800/60">
            {history.slice(0, 8).map((h) => (
              <button key={h.id}
                onClick={async () => {
                  setActive(h); setEvents(h.progress_events || []);
                  setMatches(await api.intentMatches(h.id));
                }}
                className="flex w-full items-center gap-3 px-4 py-2.5 text-left transition hover:bg-zinc-900/40">
                <span className="min-w-0 flex-1 truncate text-sm text-zinc-300">{h.raw_prompt}</span>
                {h.classified_intent && (
                  <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${INTENT_STYLE[h.classified_intent] ?? INTENT_STYLE.CUSTOM_GROWTH_REQUEST}`}>
                    {h.classified_intent.replace(/_/g, " ")}
                  </span>
                )}
                <span className={`font-mono text-[10px] ${
                  h.status === "completed" ? "text-emerald-400" :
                  h.status === "failed" ? "text-red-400" : "text-amber-400"}`}>
                  {h.status}
                </span>
              </button>
            ))}
          </div>
        </GlassCard>
      )}
    </div>
  );
}
