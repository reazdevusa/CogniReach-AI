"use client";
import { useCallback, useEffect, useState } from "react";
import {
  Bookmark, Building2, CheckCircle2, Database, Loader2, MailPlus, Plus,
  Sparkles, Target, X,
} from "lucide-react";
import { api } from "@/lib/api";
import type { CompanyIntel, GrowthRecommendation } from "@/lib/types";
import { GlassCard, GlowButton, Input, SectionTitle, Textarea } from "@/components/ui";
import { relTime } from "@/lib/utils";

const STATUS_BADGE: Record<string, string> = {
  new: "border-cyan-500/40 bg-cyan-500/10 text-cyan-300",
  saved: "border-accent/40 bg-accent/10 text-accent-soft",
  connected: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  dismissed: "border-zinc-700 bg-zinc-800/50 text-zinc-500",
};

function scoreTone(v: number) {
  return v >= 70 ? "text-emerald-300" : v >= 45 ? "text-cyan-300" : "text-zinc-400";
}

export default function GrowthEnginePage() {
  const [desc, setDesc] = useState("");
  const [savedDesc, setSavedDesc] = useState("");
  const [recs, setRecs] = useState<GrowthRecommendation[]>([]);
  const [analyzing, setAnalyzing] = useState(false);
  const [err, setErr] = useState("");
  const [pitchFor, setPitchFor] = useState<string | null>(null);
  const [moat, setMoat] = useState<CompanyIntel[]>([]);
  const [moatTotal, setMoatTotal] = useState(0);
  const [enrichDomain, setEnrichDomain] = useState("");
  const [enriching, setEnriching] = useState(false);

  const load = useCallback(async () => {
    const [p, r, c] = await Promise.all([
      api.growthProfile(), api.recommendations(), api.companies()]);
    setDesc(p.business_description || "");
    setSavedDesc(p.business_description || "");
    setRecs(r.items);
    setMoat(c.items);
    setMoatTotal(c.total);
  }, []);
  useEffect(() => { load(); }, [load]);

  async function analyze() {
    if (desc.trim().length < 20) { setErr("Describe your business in a few sentences first."); return; }
    setAnalyzing(true); setErr("");
    try {
      const r = await api.analyzeGrowth(desc.trim());
      if (r.recommendations) setRecs(r.recommendations);
      setSavedDesc(desc.trim());
      const fresh = await api.recommendations();
      setRecs(fresh.items);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Analysis failed");
    } finally {
      setAnalyzing(false);
    }
  }

  async function setStatus(id: string, status: string) {
    try {
      const r = await api.updateRecommendation(id, status);
      setRecs((rs) => status === "dismissed"
        ? rs.filter((x) => x.id !== id)
        : rs.map((x) => (x.id === id ? r : x)));
    } catch { /* keep UI unchanged on error */ }
  }

  return (
    <div className="space-y-6">
      <SectionTitle eyebrow="AI Growth Engine" title="Business advisor"
        sub="Describe your business — the engine matches marketplace counterparties and enriched companies, then writes your next move." />

      {/* Business profile */}
      <GlassCard className="p-6">
        <h2 className="mb-1 flex items-center gap-2 font-medium text-zinc-100">
          <Building2 className="h-4 w-4 text-accent-soft" /> Your business profile
        </h2>
        <p className="mb-3 text-xs text-zinc-500">
          What you do, who you serve, what you sell, who you want to meet. The
          engine embeds this and matches it against the marketplace and the
          company-intelligence moat.
        </p>
        <Textarea rows={4} value={desc} onChange={(e) => setDesc(e.target.value)}
          placeholder="e.g. We build embedded analytics infrastructure for B2B SaaS companies — white-label dashboards, usage metering, and revenue reporting. We're looking for SaaS companies with >20 employees that lack reporting, and data consultancies to partner with…" />
        <div className="mt-3 flex items-center gap-3">
          <GlowButton onClick={analyze} disabled={analyzing}>
            {analyzing
              ? <><Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> Analyzing…</>
              : <><Sparkles className="mr-1.5 h-3.5 w-3.5" /> Run AI analysis</>}
          </GlowButton>
          {savedDesc && savedDesc === desc && !analyzing && (
            <span className="flex items-center gap-1 text-xs text-emerald-400">
              <CheckCircle2 className="h-3 w-3" /> Profile saved & analyzed</span>
          )}
        </div>
        {analyzing && (
          <div className="mt-4 h-1 overflow-hidden rounded-full bg-zinc-800">
            <div className="h-full w-1/3 animate-pulse rounded-full bg-accent/70"
              style={{ animation: "pulse 1.2s ease-in-out infinite" }} />
          </div>
        )}
        {err && <p className="mt-2 text-xs text-red-400">{err}</p>}
      </GlassCard>

      {/* Intelligence moat */}
      <GlassCard className="p-6">
        <div className="mb-3 flex items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 font-medium text-zinc-100">
              <Database className="h-4 w-4 text-accent-soft" /> Company intelligence moat
            </h2>
            <p className="mt-0.5 text-xs text-zinc-500">
              Public-web enrichment per domain — tech stack, summary, embedding.
              The engine matches your profile against every row here.
            </p>
          </div>
          <span className="font-mono text-xs text-zinc-500">{moatTotal} enriched</span>
        </div>
        <div className="mb-4 flex gap-2">
          <Input value={enrichDomain} onChange={(e) => setEnrichDomain(e.target.value)}
            placeholder="domain.com — crawl & enrich" className="max-w-xs" />
          <GlowButton disabled={enriching || !enrichDomain.trim()}
            onClick={async () => {
              setEnriching(true);
              try {
                await api.enrichCompany(enrichDomain.trim().toLowerCase());
                setEnrichDomain("");
                const c = await api.companies();
                setMoat(c.items); setMoatTotal(c.total);
              } catch (e) {
                setErr(e instanceof Error ? e.message : "Enrichment failed");
              } finally { setEnriching(false); }
            }}>
            {enriching
              ? <><Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> Crawling…</>
              : <><Plus className="mr-1.5 h-3.5 w-3.5" /> Enrich</>}
          </GlowButton>
        </div>
        {moat.length > 0 && (
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {moat.map((c) => (
              <div key={c.id} className="rounded-lg border border-zinc-800 p-4">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="truncate text-sm font-medium text-zinc-100">
                    {c.company_name || c.domain}</h3>
                  {c.industry && (
                    <span className="shrink-0 rounded-full border border-zinc-700 px-2 py-0.5 font-mono text-[10px] text-zinc-400">
                      {c.industry}</span>
                  )}
                </div>
                <p className="text-xs text-zinc-500">{c.domain}
                  {c.employee_count ? ` · ~${c.employee_count} employees` : ""}</p>
                {c.business_summary && (
                  <p className="mt-2 line-clamp-3 text-xs text-zinc-400">{c.business_summary}</p>
                )}
                {c.tech_stack?.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {c.tech_stack.slice(0, 6).map((t) => (
                      <span key={t} className="rounded border border-zinc-800 bg-zinc-900 px-1.5 py-0.5 font-mono text-[10px] text-zinc-500">
                        {t}</span>
                    ))}
                  </div>
                )}
                <p className="mt-2 text-[10px] text-zinc-600">
                  {c.last_enriched_at ? `enriched ${relTime(c.last_enriched_at)}` : ""}</p>
              </div>
            ))}
          </div>
        )}
      </GlassCard>

      {/* Ranked opportunities */}
      <div>
        <h2 className="mb-3 flex items-center gap-2 text-sm font-medium uppercase tracking-wider text-zinc-400">
          <Target className="h-4 w-4 text-accent-soft" />
          High-probability business opportunities
        </h2>
        {recs.length === 0 ? (
          <GlassCard className="py-14 text-center text-sm text-zinc-500">
            {analyzing ? "Ranking opportunities…" :
              "No recommendations yet — save a business profile and run the analysis."}
          </GlassCard>
        ) : (
          <div className="space-y-3">
            {recs.map((r, i) => (
              <GlassCard key={r.id} className="p-5">
                <div className="flex items-start gap-4">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent/10 font-mono text-sm text-accent-soft">
                    {i + 1}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="font-medium text-zinc-100">
                        {r.target_name || r.target_domain || "Unknown company"}
                      </h3>
                      {r.target_domain && (
                        <span className="text-xs text-zinc-500">{r.target_domain}</span>
                      )}
                      <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase ${STATUS_BADGE[r.status] ?? STATUS_BADGE.new}`}>
                        {r.status}
                      </span>
                      <span className={`ml-auto font-mono text-sm ${scoreTone(r.match_score)}`}>
                        {r.match_score}% match
                      </span>
                    </div>
                    {r.match_reason && (
                      <p className="mt-2 text-sm text-zinc-300">{r.match_reason}</p>
                    )}
                    {r.recommended_action && (
                      <p className="mt-1 text-xs text-zinc-500">
                        <span className="text-accent-soft">Next step:</span> {r.recommended_action}
                      </p>
                    )}
                    <div className="mt-3 flex flex-wrap gap-2">
                      {r.listing_id && (
                        <button
                          onClick={async () => {
                            try {
                              await api.inquireListing(r.listing_id!, r.suggested_pitch || undefined);
                              setStatus(r.id, "connected");
                            } catch { /* already-inquired or closed */ }
                          }}
                          className="rounded-lg bg-accent/20 px-3 py-1.5 text-xs text-accent-soft transition hover:bg-accent/30">
                          Connect
                        </button>
                      )}
                      <button onClick={() => setPitchFor(pitchFor === r.id ? null : r.id)}
                        className="flex items-center gap-1.5 rounded-lg border border-zinc-700 px-3 py-1.5 text-xs text-zinc-300 transition hover:border-cyan-500/50 hover:text-cyan-300">
                        <MailPlus className="h-3 w-3" /> AI Pitch
                      </button>
                      <button onClick={() => setStatus(r.id, r.status === "saved" ? "new" : "saved")}
                        className="flex items-center gap-1.5 rounded-lg border border-zinc-700 px-3 py-1.5 text-xs text-zinc-300 transition hover:border-accent/50 hover:text-accent-soft">
                        <Bookmark className="h-3 w-3" /> {r.status === "saved" ? "Saved" : "Save"}
                      </button>
                      <button onClick={() => setStatus(r.id, "dismissed")}
                        className="ml-auto rounded-lg px-2 py-1.5 text-xs text-zinc-600 transition hover:text-zinc-400">
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    {pitchFor === r.id && r.suggested_pitch && (
                      <div className="mt-3 rounded-lg border border-cyan-500/20 bg-cyan-500/5 p-3 text-sm text-zinc-300">
                        <p className="mb-1 font-mono text-[10px] uppercase tracking-wider text-cyan-400">Suggested pitch</p>
                        {r.suggested_pitch}
                      </div>
                    )}
                    <p className="mt-2 text-[10px] text-zinc-600">{relTime(r.created_at)}</p>
                  </div>
                </div>
              </GlassCard>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
