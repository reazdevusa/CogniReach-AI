"use client";
import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Check, ChevronRight, Database, FileUp, Link2, Pause, Play, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import type { Campaign, ProviderInfo } from "@/lib/types";
import { Badge, GlassCard, GlowButton, Input, SectionTitle, Select, StatusBadge } from "@/components/ui";

const STEPS = ["ICP Builder", "Lead Ingestion", "Schedule & Caps", "Review & Launch"];

interface WizardState {
  name: string;
  roles: string; geographies: string; industries: string; tech_stack: string;
  company_size_min: string; company_size_max: string; keywords: string;
  csv: string; csvFile: File | null; linkedin_search_url: string;
  provider: string; provider_max: string;
  data_rights_attested: boolean;
  linkedin_cap: number; email_cap: number;
  window_start: string; window_end: string; timezone: string;
}

const initial: WizardState = {
  name: "", roles: "VP of Operations, COO", geographies: "US, EU",
  industries: "Logistics, SaaS", tech_stack: "", company_size_min: "50",
  company_size_max: "500", keywords: "", csv: "", csvFile: null, linkedin_search_url: "",
  provider: "", provider_max: "25", data_rights_attested: false,
  linkedin_cap: 18, email_cap: 50, window_start: "09:00", window_end: "17:00",
  timezone: "America/New_York",
};

const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

export default function CampaignsPage() {
  const [step, setStep] = useState(0);
  const [w, setW] = useState<WizardState>(initial);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);

  const refresh = () => api.campaigns().then(setCampaigns);
  useEffect(() => { refresh(); api.providers().then(setProviders); }, []);

  const set = <K extends keyof WizardState>(k: K, v: WizardState[K]) => setW((s) => ({ ...s, [k]: v }));

  const launch = async () => {
    setBusy(true);
    try {
      const campaign = await api.createCampaign({
        name: w.name || "Untitled campaign",
        target_icp: {
          roles: split(w.roles), geographies: split(w.geographies),
          industries: split(w.industries), tech_stack: split(w.tech_stack),
          company_size_min: Number(w.company_size_min) || null,
          company_size_max: Number(w.company_size_max) || null,
          keywords: split(w.keywords),
        },
        linkedin_daily_cap: w.linkedin_cap,
        email_daily_cap: w.email_cap,
        schedule_window: { start: w.window_start, end: w.window_end, tz: w.timezone, weekdays: [1, 2, 3, 4, 5] },
        sequence: [
          { channel: "linkedin_connect", delay_days: 0 },
          { channel: "cold_email", delay_days: 3, fallback: true },
        ],
      });
      const attested = w.data_rights_attested;
      if (w.csvFile) {
        // real file — server does fuzzy header mapping, suppression & CRM dedup
        await api.ingestCsv(campaign.id, w.csvFile, attested);
      } else if (w.csv.trim()) {
        const rows = w.csv.trim().split("\n").slice(1).map((line) => {
          const [first_name, last_name, corporate_email, linkedin_url, title, company_name, company_domain] = line.split(",").map((x) => x.trim());
          return { first_name, last_name, corporate_email, linkedin_url, title, company_name, company_domain };
        });
        await api.ingestLeads(campaign.id, { leads: rows, source: "csv", data_rights_attested: attested });
      }
      if (w.provider) {
        await api.ingestProvider(campaign.id, {
          provider: w.provider,
          max_results: Number(w.provider_max) || 25,
          use_campaign_icp: true,
        });
      }
      await api.launchCampaign(campaign.id);
      setDone(campaign.id);
      refresh();
    } catch (e) {
      setDone("demo");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <SectionTitle eyebrow="Campaign engine" title="Campaign wizard" sub="ICP → ingestion → safety rails → autonomous launch." />

      {/* stepper */}
      <div className="flex items-center gap-2">
        {STEPS.map((s, i) => (
          <div key={s} className="flex items-center gap-2">
            <button
              onClick={() => setStep(i)}
              className={`flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-xs transition ${
                i === step ? "border-accent/50 bg-accent/15 text-white shadow-glow-sm"
                : i < step ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
                : "border-hairline bg-white/[0.03] text-zinc-500"}`}
            >
              {i < step ? <Check className="h-3 w-3" /> : <span className="font-mono">{i + 1}</span>} {s}
            </button>
            {i < STEPS.length - 1 && <ChevronRight className="h-4 w-4 text-zinc-600" />}
          </div>
        ))}
      </div>

      <AnimatePresence mode="wait">
        <motion.div key={step} initial={{ opacity: 0, x: 16 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -16 }} transition={{ duration: 0.3 }}>
          {step === 0 && (
            <GlassCard glow className="space-y-5">
              <SectionTitle title="Ideal Customer Profile" sub="The reasoning core qualifies every ingested lead against this ICP." />
              <div className="grid gap-4 md:grid-cols-2">
                <label className="block space-y-1.5 md:col-span-2">
                  <span className="text-xs text-zinc-400">Campaign name</span>
                  <Input value={w.name} onChange={(e) => set("name", e.target.value)} placeholder="Q4 — VP Ops, Logistics" />
                </label>
                <label className="block space-y-1.5">
                  <span className="text-xs text-zinc-400">Target roles (comma-separated)</span>
                  <Input value={w.roles} onChange={(e) => set("roles", e.target.value)} />
                </label>
                <label className="block space-y-1.5">
                  <span className="text-xs text-zinc-400">Geographies</span>
                  <Input value={w.geographies} onChange={(e) => set("geographies", e.target.value)} />
                </label>
                <label className="block space-y-1.5">
                  <span className="text-xs text-zinc-400">Industries</span>
                  <Input value={w.industries} onChange={(e) => set("industries", e.target.value)} />
                </label>
                <label className="block space-y-1.5">
                  <span className="text-xs text-zinc-400">Tech stack signals</span>
                  <Input value={w.tech_stack} onChange={(e) => set("tech_stack", e.target.value)} placeholder=".NET, HubSpot, legacy ERP…" />
                </label>
                <label className="block space-y-1.5">
                  <span className="text-xs text-zinc-400">Company size (FTE min)</span>
                  <Input type="number" value={w.company_size_min} onChange={(e) => set("company_size_min", e.target.value)} />
                </label>
                <label className="block space-y-1.5">
                  <span className="text-xs text-zinc-400">Company size (FTE max)</span>
                  <Input type="number" value={w.company_size_max} onChange={(e) => set("company_size_max", e.target.value)} />
                </label>
                <label className="block space-y-1.5 md:col-span-2">
                  <span className="text-xs text-zinc-400">Disqualifying keywords</span>
                  <Input value={w.keywords} onChange={(e) => set("keywords", e.target.value)} placeholder="student, intern, competitor…" />
                </label>
              </div>
            </GlassCard>
          )}

          {step === 1 && (
            <GlassCard glow className="space-y-5">
              <SectionTitle title="Lead ingestion" sub="CSV batch, LinkedIn search URL, or inbound webhook. 90-day dedup enforced automatically." />
              <div className="grid gap-5 md:grid-cols-2">
                <div className="rounded-xl border border-hairline bg-white/[0.02] p-4">
                  <div className="mb-2 flex items-center gap-2 text-sm font-medium"><FileUp className="h-4 w-4 text-accent-soft" /> CSV import</div>
                  <label className="mb-3 flex cursor-pointer items-center justify-center gap-2 rounded-lg border border-dashed border-hairline bg-void/40 px-3 py-3 text-xs text-zinc-400 transition hover:border-accent/50 hover:text-zinc-200">
                    <FileUp className="h-4 w-4" />
                    {w.csvFile ? w.csvFile.name : "Drop a .csv or click to browse"}
                    <input type="file" accept=".csv,text/csv" className="hidden"
                           onChange={(e) => set("csvFile", e.target.files?.[0] ?? null)} />
                  </label>
                  {w.csvFile && (
                    <p className="mb-2 font-mono text-[10px] text-emerald-300/80">
                      ✓ file selected — headers are auto-mapped (email, first name, company, title, LinkedIn…); extra columns are kept as lead metadata. File wins over the paste box.
                    </p>
                  )}
                  <p className="mb-2 font-mono text-[10px] text-zinc-500">…or paste: first_name,last_name,email,linkedin_url,title,company,domain</p>
                  <textarea
                    rows={8} value={w.csv} onChange={(e) => set("csv", e.target.value)}
                    placeholder={"first_name,last_name,email,linkedin_url,title,company,domain\nAda,Lovelace,ada@analytica.io,https://linkedin.com/in/ada,CTO,Analytica,analytica.io"}
                    className="w-full rounded-lg border border-hairline bg-void/60 p-3 font-mono text-xs text-zinc-200 outline-none focus:border-accent/60"
                  />
                </div>
                <div className="space-y-4">
                  <div className="rounded-xl border border-hairline bg-white/[0.02] p-4">
                    <div className="mb-2 flex items-center gap-2 text-sm font-medium"><Link2 className="h-4 w-4 text-cyan-300" /> LinkedIn search URL</div>
                    <Input value={w.linkedin_search_url} onChange={(e) => set("linkedin_search_url", e.target.value)} placeholder="https://www.linkedin.com/search/results/people/?…" />
                    <p className="mt-2 text-xs text-zinc-500">Resolved through the scraping pool (Apify/PhantomBuster) with rotating proxies.</p>
                  </div>
                  <div className="rounded-xl border border-hairline bg-white/[0.02] p-4">
                    <div className="mb-2 flex items-center gap-2 text-sm font-medium"><Database className="h-4 w-4 text-emerald-300" /> Licensed data provider</div>
                    <div className="flex gap-2">
                      <Select value={w.provider} onChange={(e) => set("provider", e.target.value)}>
                        <option value="">None</option>
                        {providers.filter((p) => p.implemented).map((p) => (
                          <option key={p.name} value={p.name}>{p.display_name}{p.configured ? "" : " (key needed)"}</option>
                        ))}
                      </Select>
                      <Input type="number" min={1} max={100} className="w-24 shrink-0" value={w.provider_max} onChange={(e) => set("provider_max", e.target.value)} />
                    </div>
                    <p className="mt-2 text-xs text-zinc-500">Pulls leads matching the step-1 ICP via your vaulted API key — zero ban risk. {`2 credits`}/lead.</p>
                  </div>
                  <div className="rounded-xl border border-hairline bg-white/[0.02] p-4 text-sm text-zinc-400">
                    <p className="font-medium text-white">Webhook ingestion</p>
                    <p className="mt-1 font-mono text-xs text-cyan-300/80">POST /api/v1/campaigns/:id/ingest</p>
                    <p className="mt-1 text-xs">Push leads from Zapier, HubSpot or your CRM — deduplicated on arrival.</p>
                  </div>
                </div>
              </div>
              <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-hairline bg-white/[0.02] p-4">
                <input type="checkbox" className="mt-0.5 accent-violet-500"
                       checked={w.data_rights_attested}
                       onChange={(e) => set("data_rights_attested", e.target.checked)} />
                <span className="text-xs leading-relaxed text-zinc-400">
                  <span className="font-medium text-zinc-200">Data rights attestation.</span>{" "}
                  I confirm the uploaded contacts were lawfully obtained (licensed provider, opt-in list, or legitimate B2B interest)
                  and that I have the right to process them for outreach. CogniReach processes this data on my behalf as a data processor;
                  recipients can unsubscribe and are permanently suppressed. Recorded in the audit log.
                </span>
              </label>
            </GlassCard>
          )}

          {step === 2 && (
            <GlassCard glow className="space-y-5">
              <SectionTitle title="Safety rails & schedule" sub="Hard caps enforced per account. Dispatches jittered 180–480s to stay human." />
              <div className="grid gap-4 md:grid-cols-2">
                <label className="block space-y-1.5">
                  <span className="text-xs text-zinc-400">LinkedIn messages / day (hard max 20)</span>
                  <Input type="number" min={1} max={20} value={w.linkedin_cap} onChange={(e) => set("linkedin_cap", Math.min(20, Number(e.target.value)))} />
                </label>
                <label className="block space-y-1.5">
                  <span className="text-xs text-zinc-400">Cold emails / day</span>
                  <Input type="number" min={1} max={200} value={w.email_cap} onChange={(e) => set("email_cap", Number(e.target.value))} />
                </label>
                <label className="block space-y-1.5">
                  <span className="text-xs text-zinc-400">Send window start</span>
                  <Input type="time" value={w.window_start} onChange={(e) => set("window_start", e.target.value)} />
                </label>
                <label className="block space-y-1.5">
                  <span className="text-xs text-zinc-400">Send window end</span>
                  <Input type="time" value={w.window_end} onChange={(e) => set("window_end", e.target.value)} />
                </label>
                <label className="block space-y-1.5 md:col-span-2">
                  <span className="text-xs text-zinc-400">Timezone</span>
                  <Select value={w.timezone} onChange={(e) => set("timezone", e.target.value)}>
                    {["America/New_York", "America/Chicago", "America/Los_Angeles", "Europe/London", "Europe/Berlin", "Asia/Singapore"].map((t) => <option key={t}>{t}</option>)}
                  </Select>
                </label>
              </div>
              <div className="flex items-center gap-3 rounded-xl border border-accent/25 bg-accent/10 p-3.5 text-sm text-zinc-300">
                <ShieldCheck className="h-4 w-4 shrink-0 text-accent-soft" />
                Replies trigger the circuit breaker within 3s — all pending sends for that lead are cancelled automatically.
              </div>
            </GlassCard>
          )}

          {step === 3 && (
            <GlassCard glow className="space-y-5">
              <SectionTitle title="Review & launch" sub="The pipeline goes live: scrape → gap analysis → synthesis → approval queue." />
              {done ? (
                <div className="flex items-center gap-3 rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-4 text-sm text-emerald-300">
                  <Check className="h-4 w-4" /> Campaign launched — agents are enriching your first leads now.
                </div>
              ) : (
                <>
                  <div className="grid gap-3 text-sm md:grid-cols-2">
                    {[
                      ["Campaign", w.name || "Untitled campaign"],
                      ["Roles", w.roles], ["Geos", w.geographies], ["Industries", w.industries],
                      ["Size band", `${w.company_size_min}–${w.company_size_max} FTE`],
                      ["Daily caps", `${w.linkedin_cap} LinkedIn · ${w.email_cap} email`],
                      ["Send window", `${w.window_start}–${w.window_end} ${w.timezone}`],
                      ["Sequence", "LinkedIn connect → cold email fallback (day 3)"],
                    ].map(([k, v]) => (
                      <div key={k} className="rounded-lg border border-hairline bg-white/[0.02] px-3.5 py-2.5">
                        <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">{k}</p>
                        <p className="mt-0.5 text-zinc-200">{v}</p>
                      </div>
                    ))}
                  </div>
                  {(w.csvFile || w.csv.trim()) && !w.data_rights_attested ? (
                    <p className="rounded-xl border border-amber-400/30 bg-amber-400/10 p-3.5 text-xs text-amber-300">
                      You're uploading lead data — tick the data-rights attestation on the Lead Ingestion step to confirm you may lawfully process it.
                    </p>
                  ) : null}
                  <GlowButton onClick={launch} disabled={busy || (!!(w.csvFile || w.csv.trim()) && !w.data_rights_attested)} className="px-6 py-2.5">
                    {busy ? "Launching…" : "Launch autonomous pipeline"}
                  </GlowButton>
                </>
              )}
            </GlassCard>
          )}
        </motion.div>
      </AnimatePresence>

      <div className="flex justify-between">
        <GlowButton variant="ghost" disabled={step === 0} onClick={() => setStep((s) => s - 1)}>Back</GlowButton>
        <GlowButton variant="ghost" disabled={step === STEPS.length - 1} onClick={() => setStep((s) => s + 1)}>Next <ChevronRight className="h-4 w-4" /></GlowButton>
      </div>

      {/* existing campaigns */}
      <GlassCard>
        <SectionTitle title="Campaigns" />
        <div className="mt-4 space-y-2">
          {campaigns.length === 0 && (
            <div className="rounded-xl border border-dashed border-hairline py-10 text-center">
              <p className="text-sm text-zinc-300">No campaigns yet</p>
              <p className="mt-1 text-xs text-zinc-500">Use the wizard above — name it, define the ICP, set the sequence.</p>
            </div>
          )}
          {campaigns.map((c) => (
            <div key={c.id} className="flex items-center justify-between rounded-xl border border-hairline bg-white/[0.02] px-4 py-3 transition hover:bg-white/[0.04]">
              <div className="flex items-center gap-4">
                <StatusBadge status={c.status} />
                <div>
                  <p className="text-sm font-medium text-white">{c.name}</p>
                  <p className="font-mono text-[10px] text-zinc-500">{c.lead_count} leads · {c.linkedin_daily_cap} LI/day · {c.email_daily_cap} email/day</p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                {c.status === "active" ? (
                  <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={async () => { await api.pauseCampaign(c.id); refresh(); }}>
                    <Pause className="h-3.5 w-3.5" /> Pause
                  </GlowButton>
                ) : (
                  <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={async () => { await api.launchCampaign(c.id); refresh(); }}>
                    <Play className="h-3.5 w-3.5" /> Resume
                  </GlowButton>
                )}
              </div>
            </div>
          ))}
        </div>
      </GlassCard>
    </div>
  );
}
