"use client";
import { useCallback, useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowRightLeft, Building2, Handshake, Plus, Search, Sparkles, Store, X,
} from "lucide-react";
import { api } from "@/lib/api";
import type { ListingPage, MarketplaceDeal, MarketplaceListing } from "@/lib/types";
import { GlassCard, GlowButton, Input, SectionTitle, Select, Textarea } from "@/components/ui";
import { relTime } from "@/lib/utils";

const TYPE_BADGE: Record<string, string> = {
  sell: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  buy: "border-cyan-500/40 bg-cyan-500/10 text-cyan-300",
};

const STATUS_BADGE: Record<string, string> = {
  active: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  paused: "border-amber-500/40 bg-amber-500/10 text-amber-300",
  closed: "border-zinc-700 bg-zinc-800/50 text-zinc-500",
};

const DEAL_BADGE: Record<string, string> = {
  inquiry: "border-cyan-500/40 bg-cyan-500/10 text-cyan-300",
  negotiating: "border-accent/40 bg-accent/10 text-accent-soft",
  closed_won: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  closed_lost: "border-zinc-700 bg-zinc-800/50 text-zinc-500",
};

export default function MarketplacePage() {
  const [tab, setTab] = useState<"sell" | "buy" | "deals">("sell");
  const [page, setPage] = useState<ListingPage>({ items: [], total: 0, page: 1, per_page: 20 });
  const [deals, setDeals] = useState<MarketplaceDeal[]>([]);
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [mine, setMine] = useState(false);
  const [pg, setPg] = useState(1);
  const [busy, setBusy] = useState(false);
  const [showCreate, setShowCreate] = useState(false);
  const [matchesFor, setMatchesFor] = useState<string | null>(null);
  const [matches, setMatches] = useState<MarketplaceListing[]>([]);
  const [inquireMsg, setInquireMsg] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState("");
  const [form, setForm] = useState({
    listing_type: "sell" as "sell" | "buy", title: "", description: "",
    category: "", pricing_model: "", target_icp: "",
    company_name: "", company_domain: "",
  });

  const load = useCallback(async () => {
    setBusy(true);
    try {
      if (tab === "deals") {
        const d = await api.deals();
        setDeals(d.items);
      } else {
        setPage(await api.listings({
          type: tab, category: category || undefined, q: q || undefined,
          mine: mine || undefined, page: pg,
        }));
      }
    } finally {
      setBusy(false);
    }
  }, [tab, category, q, mine, pg]);

  useEffect(() => { load(); }, [load]);

  async function create() {
    if (!form.title.trim() || form.description.trim().length < 10) return;
    await api.createListing({
      ...form,
      category: form.category || null, pricing_model: form.pricing_model || null,
      target_icp: form.target_icp || null, company_name: form.company_name || null,
      company_domain: form.company_domain || null,
    });
    setShowCreate(false);
    setForm({ listing_type: "sell", title: "", description: "", category: "",
      pricing_model: "", target_icp: "", company_name: "", company_domain: "" });
    setTab(form.listing_type);
    load();
  }

  async function smartMatch(id: string) {
    setMatchesFor(id); setMatches([]);
    try {
      const r = await api.listingMatches(id);
      setMatches(r.matches);
    } catch { setMatches([]); }
  }

  async function inquire(id: string) {
    try {
      await api.inquireListing(id, inquireMsg[id] || undefined);
      setNotice("Inquiry sent — the counterparty sees it in their deal pipeline.");
      setTimeout(() => setNotice(""), 4000);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Inquiry failed");
      setTimeout(() => setNotice(""), 4000);
    }
  }

  const totalPages = Math.max(1, Math.ceil(page.total / page.per_page));

  return (
    <div className="space-y-6">
      <SectionTitle eyebrow="B2B Marketplace" title="Buy & sell, AI-matched"
        sub="List what you're selling or what you're buying — the AI engine matches counterparties semantically." />

      {notice && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-sm text-emerald-200">{notice}</div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex rounded-lg border border-zinc-800 bg-zinc-900/50 p-1">
          {(["sell", "buy", "deals"] as const).map((t) => (
            <button key={t} onClick={() => { setTab(t); setPg(1); }}
              className={`rounded-md px-4 py-1.5 text-xs font-medium uppercase tracking-wider transition ${
                tab === t ? "bg-accent/20 text-accent-soft" : "text-zinc-500 hover:text-zinc-300"}`}>
              {t === "sell" ? "Sell Offerings" : t === "buy" ? "Buy Requests" : "My Deals"}
            </button>
          ))}
        </div>
        {tab !== "deals" && (
          <>
            <div className="relative">
              <Search className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-600" />
              <Input value={q} onChange={(e) => { setQ(e.target.value); setPg(1); }}
                placeholder="Semantic search…" className="w-64 pl-8" />
            </div>
            <Input value={category} onChange={(e) => { setCategory(e.target.value); setPg(1); }}
              placeholder="Category" className="w-40" />
            <label className="flex cursor-pointer items-center gap-2 text-xs text-zinc-400">
              <input type="checkbox" checked={mine}
                onChange={(e) => { setMine(e.target.checked); setPg(1); }}
                className="accent-cyan-500" />
              My listings only
            </label>
          </>
        )}
        <div className="ml-auto">
          <GlowButton onClick={() => setShowCreate(true)}>
            <Plus className="mr-1.5 h-3.5 w-3.5" /> New listing
          </GlowButton>
        </div>
      </div>

      {tab === "deals" ? (
        <GlassCard>
          {deals.length === 0 ? (
            <p className="py-10 text-center text-sm text-zinc-500">
              No deals yet — inquire on a listing to open a negotiation.</p>
          ) : (
            <div className="divide-y divide-zinc-800/60">
              {deals.map((d) => (
                <div key={d.id} className="flex items-center gap-4 px-4 py-3">
                  <Handshake className="h-4 w-4 shrink-0 text-zinc-500" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm text-zinc-200">{d.message || "Deal inquiry"}</p>
                    <p className="text-xs text-zinc-500">{relTime(d.created_at)}</p>
                  </div>
                  <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider ${DEAL_BADGE[d.status]}`}>
                    {d.status.replace(/_/g, " ")}
                  </span>
                </div>
              ))}
            </div>
          )}
        </GlassCard>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {page.items.map((l) => (
            <GlassCard key={l.id} className="flex flex-col gap-3 p-5">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider ${TYPE_BADGE[l.listing_type]}`}>
                    {l.listing_type}
                  </span>
                  <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider ${STATUS_BADGE[l.status]}`}>
                    {l.status}
                  </span>
                </div>
                {l.score != null && (
                  <span className="font-mono text-xs text-cyan-300">{l.score}% match</span>
                )}
              </div>
              <div>
                <h3 className="font-medium text-zinc-100">{l.title}</h3>
                {(l.company_name || l.company_domain) && (
                  <p className="mt-0.5 flex items-center gap-1 text-xs text-zinc-500">
                    <Building2 className="h-3 w-3" />
                    {l.company_name || l.company_domain}
                    {l.company_domain && l.company_name ? ` · ${l.company_domain}` : ""}
                  </p>
                )}
              </div>
              <p className="line-clamp-3 text-sm text-zinc-400">{l.description}</p>
              <div className="mt-auto flex flex-wrap gap-x-4 gap-y-1 text-xs text-zinc-500">
                {l.category && <span>Category: {l.category}</span>}
                {l.pricing_model && <span>Pricing: {l.pricing_model}</span>}
                <span>{relTime(l.created_at)}</span>
              </div>
              <div className="flex gap-2 border-t border-zinc-800/60 pt-3">
                <GlowButton className="flex-1 text-xs" onClick={() => smartMatch(l.id)}>
                  <Sparkles className="mr-1.5 h-3 w-3" /> AI Smart Match
                </GlowButton>
                <button onClick={() => inquire(l.id)}
                  className="rounded-lg border border-zinc-700 px-3 py-1.5 text-xs text-zinc-300 transition hover:border-cyan-500/50 hover:text-cyan-300">
                  Inquire
                </button>
              </div>
            </GlassCard>
          ))}
          {page.items.length === 0 && !busy && (
            <GlassCard className="col-span-full py-16 text-center text-sm text-zinc-500">
              No listings yet{tab === "sell" ? " — be the first to offer something." : " — post a buy request."}
            </GlassCard>
          )}
        </div>
      )}

      {tab !== "deals" && totalPages > 1 && (
        <div className="flex items-center justify-center gap-3 text-xs text-zinc-400">
          <button disabled={pg <= 1} onClick={() => setPg(pg - 1)}
            className="rounded border border-zinc-700 px-3 py-1 disabled:opacity-40">Prev</button>
          <span>Page {pg} / {totalPages}</span>
          <button disabled={pg >= totalPages} onClick={() => setPg(pg + 1)}
            className="rounded border border-zinc-700 px-3 py-1 disabled:opacity-40">Next</button>
        </div>
      )}

      {/* Create listing modal */}
      <AnimatePresence>
        {showCreate && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
            onClick={() => setShowCreate(false)}>
            <motion.div initial={{ scale: 0.95, y: 10 }} animate={{ scale: 1, y: 0 }}
              exit={{ scale: 0.95, y: 10 }} onClick={(e) => e.stopPropagation()}
              className="w-full max-w-lg space-y-4 rounded-xl border border-zinc-800 bg-zinc-950 p-6">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-semibold text-zinc-100">New marketplace listing</h2>
                  <button onClick={() => setShowCreate(false)}><X className="h-4 w-4 text-zinc-500" /></button>
                </div>
                <div className="flex gap-2">
                  {(["sell", "buy"] as const).map((t) => (
                    <button key={t} onClick={() => setForm({ ...form, listing_type: t })}
                      className={`flex-1 rounded-lg border px-3 py-2 text-sm capitalize transition ${
                        form.listing_type === t
                          ? "border-accent/50 bg-accent/10 text-accent-soft"
                          : "border-zinc-800 text-zinc-500 hover:text-zinc-300"}`}>
                      {t === "sell" ? "Selling" : "Looking to buy"}
                    </button>
                  ))}
                </div>
                <Input placeholder="Title" value={form.title}
                  onChange={(e) => setForm({ ...form, title: e.target.value })} />
                <Textarea rows={3} placeholder="What are you offering or looking for?"
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })} />
                <div className="grid grid-cols-2 gap-3">
                  <Input placeholder="Category" value={form.category}
                    onChange={(e) => setForm({ ...form, category: e.target.value })} />
                  <Input placeholder="Pricing model" value={form.pricing_model}
                    onChange={(e) => setForm({ ...form, pricing_model: e.target.value })} />
                  <Input placeholder="Company name" value={form.company_name}
                    onChange={(e) => setForm({ ...form, company_name: e.target.value })} />
                  <Input placeholder="Company domain" value={form.company_domain}
                    onChange={(e) => setForm({ ...form, company_domain: e.target.value })} />
                </div>
                <Textarea rows={2} placeholder="Target buyer profile (optional)"
                  value={form.target_icp}
                  onChange={(e) => setForm({ ...form, target_icp: e.target.value })} />
                <GlowButton className="w-full" onClick={create}
                  disabled={!form.title.trim() || form.description.trim().length < 10}>
                  Publish listing
                </GlowButton>
              </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Smart-match drawer */}
      <AnimatePresence>
        {matchesFor && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex justify-end bg-black/50"
            onClick={() => setMatchesFor(null)}>
            <motion.div initial={{ x: 400 }} animate={{ x: 0 }} exit={{ x: 400 }}
              onClick={(e) => e.stopPropagation()}
              className="h-full w-full max-w-md overflow-y-auto border-l border-zinc-800 bg-zinc-950 p-6">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-lg font-semibold text-zinc-100">
                  <Sparkles className="h-4 w-4 text-accent-soft" /> AI Smart Matches
                </h2>
                <button onClick={() => setMatchesFor(null)}><X className="h-4 w-4 text-zinc-500" /></button>
              </div>
              {matches.length === 0 ? (
                <p className="py-10 text-center text-sm text-zinc-500">
                  No strong counterparties found yet — matches improve as the marketplace grows.</p>
              ) : matches.map((m) => (
                <div key={m.id} className="mb-3 rounded-lg border border-zinc-800 p-4">
                  <div className="flex items-center justify-between">
                    <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase ${TYPE_BADGE[m.listing_type]}`}>
                      {m.listing_type}
                    </span>
                    <span className="font-mono text-sm text-cyan-300">{m.score}%</span>
                  </div>
                  <h3 className="mt-2 font-medium text-zinc-100">{m.title}</h3>
                  <p className="mt-1 text-xs text-zinc-500">
                    {m.company_name || m.company_domain || ""}</p>
                  <p className="mt-2 line-clamp-3 text-sm text-zinc-400">{m.description}</p>
                  <div className="mt-3 flex gap-2">
                    <Input placeholder="Optional message…" value={inquireMsg[m.id] || ""}
                      onChange={(e) => setInquireMsg({ ...inquireMsg, [m.id]: e.target.value })}
                      className="flex-1 text-xs" />
                    <button onClick={() => inquire(m.id)}
                      className="rounded-lg bg-accent/20 px-3 text-xs text-accent-soft hover:bg-accent/30">
                      <ArrowRightLeft className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
