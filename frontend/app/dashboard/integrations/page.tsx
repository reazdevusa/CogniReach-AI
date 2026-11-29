"use client";
import { useEffect, useState } from "react";
import {
  Calendar, Coins, Copy, CreditCard, Database, FileText, Globe, KeyRound, Linkedin, MailPlus, Plug,
  ShieldCheck, ShieldOff, Trash2, Webhook,
} from "lucide-react";
import { api } from "@/lib/api";
import { getToken } from "@/lib/auth";
import { mock } from "@/lib/mock";
import type {
  ApiKey, ApiKeyCreated, BillingInfo, CredentialMeta, Mailbox, ProviderInfo,
  WebhookEndpointMeta,
} from "@/lib/types";
import { Badge, GlassCard, GlowButton, Input, PasswordInput, SectionTitle, Select } from "@/components/ui";

const CRED_KINDS = [
  { value: "linkedin_session", label: "LinkedIn session (Unipile account id / li_at cookie)" },
  { value: "smtp", label: "SMTP credentials" },
  { value: "api_key", label: "API key" },
  { value: "proxy", label: "Proxy endpoint" },
  { value: "webhook_secret", label: "Webhook signing secret" },
];

const EVENTS = ["positive_reply", "booked_call", "sequence_paused", "cap_reached"];

/** Deepest "get your API key" page per provider. Cognism/ZoomInfo keys are
 * contract-gated, so their homepage is the honest entry point. */
const KEY_URL: Record<string, string> = {
  apollo: "https://app.apollo.io/#/settings/integrations/api",
  pdl: "https://dashboard.peopledatalabs.com",
};
const TIERS = ["starter", "pro", "enterprise"] as const;

export default function IntegrationsPage() {
  const [creds, setCreds] = useState<CredentialMeta[]>([]);
  const [endpoints, setEndpoints] = useState<WebhookEndpointMeta[]>([]);
  const [billing, setBilling] = useState<BillingInfo>(mock.billing);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [provKeys, setProvKeys] = useState<Record<string, string>>({});
  const [form, setForm] = useState({ kind: "api_key", label: "", secret: "" });
  const [wh, setWh] = useState({ url: "", provider: "slack", events: ["positive_reply"] });
  const [proxies, setProxies] = useState("");
  const [calendly, setCalendly] = useState("");
  const [calendlySaved, setCalendlySaved] = useState(false);
  const [calToken, setCalToken] = useState("");
  const [calTokenSaved, setCalTokenSaved] = useState(false);
  const [calStatus, setCalStatus] = useState<{
    google_connected: boolean; google_auto_refresh: boolean;
    calendly_url: string | null } | null>(null);
  const [calMsg, setCalMsg] = useState("");
  const [billingMsg, setBillingMsg] = useState("");
  const [mailboxes, setMailboxes] = useState<Mailbox[]>([]);
  const [mbForm, setMbForm] = useState({ label: "", email_address: "", from_name: "", smtp_host: "", smtp_port: "587", smtp_user: "", smtp_password: "", daily_cap: "30" });
  const [apiKeys, setApiKeys] = useState<ApiKey[]>([]);
  const [newKeyName, setNewKeyName] = useState("");
  const [freshKey, setFreshKey] = useState<ApiKeyCreated | null>(null);

  const refresh = () => {
    api.credentials().then(setCreds);
    api.webhookEndpoints().then(setEndpoints);
    api.billingInfo().then(setBilling);
    api.providers().then(setProviders);
    api.mailboxes().then(setMailboxes);
    api.apiKeys().then(setApiKeys);
    api.calendarStatus().then((s) => {
      setCalStatus(s);
      if (s.calendly_url) setCalendly(s.calendly_url);
    });
  };
  useEffect(() => {
    refresh();
    const params = new URLSearchParams(window.location.search);
    const q = params.get("calendar");
    if (q === "connected")
      setCalMsg("Google Calendar connected — token auto-refreshes, no re-pasting needed.");
    if (q === "error")
      setCalMsg("Connection failed — check GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET in backend .env, or use a token / Calendly link instead.");
    const b = params.get("billing") ?? params.get("topup");
    if (b === "success") setBillingMsg("Payment complete — credits will appear shortly.");
    if (b === "cancelled") setBillingMsg("Checkout cancelled — no charge was made.");
  }, []);

  return (
    <div className="space-y-6">
      <SectionTitle eyebrow="Control plane" title="Integrations & billing" sub="Secrets are AES-256-GCM encrypted per-tenant and write-only after storage." />

      <div className="grid gap-6 xl:grid-cols-2">
        <div className="space-y-6">
          {/* ---- credentials vault ---- */}
          <GlassCard glow>
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-accent-soft" />
            <SectionTitle title="Encryption vault" sub="LinkedIn sessions, SMTP creds, API keys." />
          </div>
          <div className="mt-4 space-y-2">
            {creds.map((c) => (
              <div key={c.id} className="flex items-center justify-between rounded-xl border border-hairline bg-white/[0.02] px-3.5 py-2.5">
                <div className="flex items-center gap-3">
                  {c.kind === "linkedin_session" ? <Linkedin className="h-4 w-4 text-cyan-300" /> : <KeyRound className="h-4 w-4 text-zinc-500" />}
                  <div>
                    <p className="text-sm text-zinc-200">{c.label}</p>
                    <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">{c.kind}</p>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <Badge tone="green">AES-256-GCM</Badge>
                  <button onClick={async () => { await api.deleteCredential(c.id); refresh(); }} className="text-zinc-500 hover:text-red-300">
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
          <div className="mt-4 grid gap-2 border-t border-hairline pt-4">
            <Select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
              {CRED_KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
            </Select>
            <Input placeholder="Label (e.g. unipile_account)" value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} />
            <PasswordInput placeholder="Secret — encrypted on write, never displayed again" value={form.secret} onChange={(e) => setForm({ ...form, secret: e.target.value })} />
            <GlowButton onClick={async () => { await api.storeCredential(form); setForm({ kind: "api_key", label: "", secret: "" }); refresh(); }}>
              <ShieldCheck className="h-4 w-4" /> Encrypt & store
            </GlowButton>
          </div>
        </GlassCard>

          {/* ---- licensed data providers (BYOK) ---- */}
          <GlassCard>
            <div className="flex items-center gap-2">
              <Database className="h-4 w-4 text-accent-soft" />
              <SectionTitle title="Licensed data providers" sub="Bring your own key — the data license stays with your provider account." />
            </div>
            <div className="mt-4 space-y-3">
              {providers.map((p) => (
                <div key={p.name} className="rounded-xl border border-hairline bg-white/[0.02] p-3.5">
                  <div className="flex items-center justify-between">
                    <div>
                      <p className="text-sm font-medium text-white">{p.display_name}</p>
                      <p className="font-mono text-[10px] text-zinc-500">
                        {!p.implemented
                          ? "coming soon"
                          : (p.name === "zoominfo" || p.name === "cognism")
                            ? `enterprise contract · vault label: ${p.vault_label}`
                            : `vault label: ${p.vault_label}`}
                      </p>
                    </div>
                    <div className="flex flex-col items-end gap-1">
                      <Badge tone={p.configured ? "green" : p.implemented ? "amber" : "zinc"}>
                        {p.configured ? "connected" : p.implemented ? "key needed" : "coming soon"}
                      </Badge>
                      {p.implemented && !p.configured && (
                        <a href={KEY_URL[p.name] ?? p.homepage} target="_blank" rel="noreferrer"
                          className="font-mono text-[10px] text-accent-soft transition hover:underline"
                          title={`Get a ${p.display_name} API key`}>
                          Get key →
                        </a>
                      )}
                    </div>
                  </div>
                  {p.implemented && !p.configured && (
                    <div className="mt-2.5 flex gap-2">
                      <PasswordInput
                        placeholder={p.name === "zoominfo" ? "ZoomInfo username:password" : `${p.display_name} API key`}
                        value={provKeys[p.name] ?? ""}
                        onChange={(e) => setProvKeys((s) => ({ ...s, [p.name]: e.target.value }))}
                      />
                      <GlowButton
                        variant="ghost" className="shrink-0 px-3 py-1.5 text-xs"
                        onClick={async () => {
                          if (!provKeys[p.name]) return;
                          await api.storeCredential({ kind: "api_key", label: p.vault_label, secret: provKeys[p.name] });
                          setProvKeys((s) => ({ ...s, [p.name]: "" }));
                          refresh();
                        }}
                      >
                        <ShieldCheck className="h-3.5 w-3.5" /> Save
                      </GlowButton>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </GlassCard>
        </div>

        <div className="space-y-6">
          {/* ---- proxy guard ---- */}
          <GlassCard>
            <div className="flex items-center gap-2">
              <Globe className="h-4 w-4 text-cyan-300" />
              <SectionTitle title="Proxy & anti-bot guard" sub="Rotational pool with exponential backoff and per-domain throttling." />
            </div>
            <textarea
              rows={3} value={proxies} onChange={(e) => setProxies(e.target.value)}
              placeholder="http://user:pass@host:port — one per line"
              className="mt-4 w-full rounded-xl border border-hairline bg-white/[0.04] p-3 font-mono text-xs text-zinc-200 outline-none focus:border-accent/60"
            />
            <div className="mt-3 flex items-center justify-between">
              <p className="font-mono text-[10px] text-zinc-500">Max {`0.5 req/s`}/domain · jitter 0.3–1.4s · 5× exponential retries</p>
              <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => api.updateTenant({ proxy_list: proxies.split("\n").filter(Boolean) })}>
                Save pool
              </GlowButton>
            </div>
          </GlassCard>

          {/* ---- calendar & booking ---- */}
          <GlassCard>
            <div className="flex items-center gap-2">
              <Calendar className="h-4 w-4 text-accent-soft" />
              <SectionTitle title="Calendar & booking" sub="How replies turn into meetings — pick one, or mix them." />
            </div>
            <div className="mt-3 space-y-4">
              {calMsg && <p className="text-xs text-emerald-300">{calMsg}</p>}

              {/* 1 — one-click OAuth */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <p className="text-xs text-zinc-400">
                    <span className="text-zinc-300 font-medium">Google Calendar</span> — one-click connect.
                    Auto-booking picks free slots and sends Meet invites itself.
                  </p>
                  {calStatus?.google_connected && (
                    <span className="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2 py-0.5 text-[10px] text-emerald-300">
                      connected{calStatus.google_auto_refresh ? " · auto-refresh" : ""}
                    </span>
                  )}
                </div>
                <div className="flex gap-2">
                  <GlowButton className="px-3 py-1.5 text-xs"
                    onClick={async () => {
                      try {
                        const r = await api.calendarConnect();
                        window.location.href = r.url;
                      } catch (e) {
                        setCalMsg(e instanceof Error ? e.message : "Connect failed");
                      }
                    }}>
                    Connect Google Calendar
                  </GlowButton>
                  {calStatus?.google_connected && (
                    <GlowButton variant="ghost" className="px-3 py-1.5 text-xs"
                      onClick={async () => {
                        await api.calendarDisconnect();
                        setCalStatus({ ...calStatus, google_connected: false });
                      }}>
                      Disconnect
                    </GlowButton>
                  )}
                </div>
              </div>

              {/* 2 — manual token */}
              <div className="space-y-2 border-t border-hairline pt-3">
                <p className="text-xs text-zinc-400">
                  <span className="text-zinc-300 font-medium">Manual token</span> — quick test.
                  Paste an OAuth token directly (expires ~1h).
                </p>
                <Input value={calToken}
                  onChange={(e) => { setCalToken(e.target.value); setCalTokenSaved(false); }}
                  placeholder="OAuth access token (scope: calendar.events) — not your password"
                  name="gcal_oauth_token" autoComplete="new-password" type="password" />
                <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" disabled={!calToken.trim()}
                  onClick={async () => {
                    await api.updateTenant({ calendar_token: calToken.trim() });
                    setCalToken(""); setCalTokenSaved(true);
                  }}>
                  {calTokenSaved ? "Connected" : "Use this token"}
                </GlowButton>
                <p className="font-mono text-[10px] text-zinc-600">
                  Generate at developers.google.com/oauthplayground — scope calendar.events.
                </p>
              </div>

              {/* 3 — Calendly link */}
              <div className="space-y-2 border-t border-hairline pt-3">
                <p className="text-xs text-zinc-400">
                  <span className="text-zinc-300 font-medium">Calendly link</span> — zero setup.
                  Pitches include it as the booking CTA; signups land as booked meetings.
                </p>
                <Input value={calendly}
                  onChange={(e) => { setCalendly(e.target.value); setCalendlySaved(false); }}
                  placeholder="https://calendly.com/you/intro-call" name="calendly_url" autoComplete="off" />
                <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" disabled={!calendly.trim()}
                  onClick={async () => {
                    await api.updateTenant({ calendly_url: calendly.trim() });
                    setCalendlySaved(true);
                  }}>
                  {calendlySaved ? "Saved" : "Save booking link"}
                </GlowButton>
              </div>
            </div>
          </GlassCard>

          {/* ---- outbound webhooks ---- */}
          <GlassCard>
            <div className="flex items-center gap-2">
              <Webhook className="h-4 w-4 text-accent-soft" />
              <SectionTitle title="Webhook engine" sub="Instant alerts on positive replies — Slack, HubSpot, Zapier, Calendly." />
            </div>
            <div className="mt-4 space-y-2">
              {endpoints.map((e) => (
                <div key={e.id} className="flex items-center justify-between rounded-xl border border-hairline bg-white/[0.02] px-3.5 py-2.5">
                  <div className="min-w-0">
                    <p className="truncate font-mono text-xs text-zinc-300">{e.url}</p>
                    <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">{e.provider} · {e.subscribed_events.join(", ") || "all events"}</p>
                  </div>
                  <Badge tone={e.is_active ? "green" : "zinc"}>{e.is_active ? "active" : "off"}</Badge>
                </div>
              ))}
            </div>
            <div className="mt-4 grid gap-2 border-t border-hairline pt-4">
              <div className="grid grid-cols-3 gap-2">
                <Input className="col-span-2" placeholder="https://hooks.slack.com/…" value={wh.url} onChange={(e) => setWh({ ...wh, url: e.target.value })} />
                <Select value={wh.provider} onChange={(e) => setWh({ ...wh, provider: e.target.value })}>
                  {["slack", "hubspot", "zapier", "calendly", "custom"].map((p) => <option key={p}>{p}</option>)}
                </Select>
              </div>
              <div className="flex flex-wrap gap-2">
                {EVENTS.map((ev) => (
                  <button
                    key={ev}
                    onClick={() => setWh((s) => ({ ...s, events: s.events.includes(ev) ? s.events.filter((x) => x !== ev) : [...s.events, ev] }))}
                    className={`rounded-full border px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider transition ${wh.events.includes(ev) ? "border-accent/50 bg-accent/15 text-white" : "border-hairline text-zinc-500"}`}
                  >
                    {ev}
                  </button>
                ))}
              </div>
              <GlowButton variant="ghost" onClick={async () => { await api.createWebhookEndpoint({ url: wh.url, provider: wh.provider, subscribed_events: wh.events }); setWh({ url: "", provider: "slack", events: ["positive_reply"] }); refresh(); }}>
                <Plug className="h-4 w-4" /> Add endpoint
              </GlowButton>
            </div>
          </GlassCard>
        </div>
      </div>

      {/* ---- growth surfaces ---- */}
      <div className="grid gap-6 xl:grid-cols-2">
        {/* sending mailboxes */}
        <GlassCard>
          <div className="flex items-center gap-2">
            <MailPlus className="h-4 w-4 text-cyan-300" />
            <SectionTitle title="Sending mailboxes" sub="Rotation pool — volume is spread across active mailboxes under daily caps. Passwords are vaulted." />
          </div>
          <div className="mt-4 space-y-2">
            {mailboxes.length === 0 && <p className="py-3 text-center text-xs text-zinc-500">No mailboxes — sends fall back to the platform default domain.</p>}
            {mailboxes.map((m) => (
              <div key={m.id} className="flex items-center justify-between rounded-xl border border-hairline bg-white/[0.02] px-3.5 py-2.5">
                <div>
                  <p className="text-sm text-zinc-200">{m.email_address}</p>
                  <p className="font-mono text-[10px] text-zinc-500">{m.label} · {m.sends_today}/{m.daily_cap} today · {m.provider}</p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={m.health === "good" ? "green" : m.health === "warming" ? "amber" : "red"}>{m.health}</Badge>
                  <Badge tone={m.is_active ? "cyan" : "zinc"}>{m.is_active ? "rotating" : "paused"}</Badge>
                  <button title="Probe SMTP" onClick={async () => { await api.testMailbox(m.id).catch(() => {}); refresh(); }} className="text-zinc-500 hover:text-cyan-300">
                    <ShieldCheck className="h-4 w-4" />
                  </button>
                  <button onClick={async () => { await api.updateMailbox(m.id, { is_active: !m.is_active }); refresh(); }} className="text-zinc-500 hover:text-amber-300">
                    {m.is_active ? <ShieldOff className="h-4 w-4" /> : <ShieldCheck className="h-4 w-4" />}
                  </button>
                  <button onClick={async () => { await api.deleteMailbox(m.id); refresh(); }} className="text-zinc-500 hover:text-red-300">
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
          <div className="mt-4 grid gap-2 border-t border-hairline pt-4">
            <div className="grid grid-cols-2 gap-2">
              <Input placeholder="Label (e.g. Rep A — Gmail)" value={mbForm.label} onChange={(e) => setMbForm({ ...mbForm, label: e.target.value })} />
              <Input placeholder="rep@yourdomain.com" value={mbForm.email_address} onChange={(e) => setMbForm({ ...mbForm, email_address: e.target.value })} />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <Input placeholder="From name" value={mbForm.from_name} onChange={(e) => setMbForm({ ...mbForm, from_name: e.target.value })} />
              <Input placeholder="Daily cap" type="number" value={mbForm.daily_cap} onChange={(e) => setMbForm({ ...mbForm, daily_cap: e.target.value })} />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <Input className="col-span-2" placeholder="SMTP host (e.g. smtp.gmail.com)" value={mbForm.smtp_host} onChange={(e) => setMbForm({ ...mbForm, smtp_host: e.target.value })} />
              <Input placeholder="Port" type="number" value={mbForm.smtp_port} onChange={(e) => setMbForm({ ...mbForm, smtp_port: e.target.value })} />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <Input placeholder="SMTP user" value={mbForm.smtp_user} onChange={(e) => setMbForm({ ...mbForm, smtp_user: e.target.value })} />
              <PasswordInput placeholder="SMTP password / app password" value={mbForm.smtp_password} onChange={(e) => setMbForm({ ...mbForm, smtp_password: e.target.value })} />
            </div>
            <GlowButton variant="ghost" onClick={async () => {
              await api.createMailbox({ ...mbForm, smtp_port: Number(mbForm.smtp_port) || 587, daily_cap: Number(mbForm.daily_cap) || 30 });
              setMbForm({ label: "", email_address: "", from_name: "", smtp_host: "", smtp_port: "587", smtp_user: "", smtp_password: "", daily_cap: "30" });
              refresh();
            }}>
              <MailPlus className="h-4 w-4" /> Connect mailbox
            </GlowButton>
          </div>
        </GlassCard>

        {/* API keys */}
        <GlassCard>
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-amber-300" />
            <SectionTitle title="Public API keys" sub="crk_… keys for the REST API (/api/public/v1) and MCP tools. Shown once at creation." />
          </div>
          {freshKey && (
            <div className="mt-4 rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-3.5">
              <p className="text-xs text-emerald-300">New key — copy it now, it won't be shown again:</p>
              <div className="mt-1.5 flex items-center gap-2">
                <code className="flex-1 truncate rounded bg-void/60 px-2 py-1.5 font-mono text-xs text-white">{freshKey.key}</code>
                <button onClick={() => navigator.clipboard.writeText(freshKey.key)} className="text-zinc-400 hover:text-white"><Copy className="h-4 w-4" /></button>
              </div>
            </div>
          )}
          <div className="mt-4 space-y-2">
            {apiKeys.map((k) => (
              <div key={k.id} className="flex items-center justify-between rounded-xl border border-hairline bg-white/[0.02] px-3.5 py-2.5">
                <div>
                  <p className="text-sm text-zinc-200">{k.name}</p>
                  <p className="font-mono text-[10px] text-zinc-500">{k.prefix}… · {k.scopes.join(", ")}</p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={k.is_active ? "green" : "zinc"}>{k.is_active ? "live" : "revoked"}</Badge>
                  {k.is_active && (
                    <button onClick={async () => { await api.revokeApiKey(k.id); refresh(); }} className="text-zinc-500 hover:text-red-300">
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
          <div className="mt-4 flex gap-2 border-t border-hairline pt-4">
            <Input placeholder="Key name (e.g. Zapier prod)" value={newKeyName} onChange={(e) => setNewKeyName(e.target.value)} />
            <GlowButton variant="ghost" className="shrink-0 px-3 py-1.5 text-xs" onClick={async () => {
              if (!newKeyName.trim()) return;
              setFreshKey(await api.createApiKey({ name: newKeyName.trim(), scopes: ["leads:read", "leads:write", "campaigns:read", "stats:read"] }));
              setNewKeyName("");
              refresh();
            }}>
              <KeyRound className="h-3.5 w-3.5" /> Mint key
            </GlowButton>
          </div>
        </GlassCard>
      </div>

      {/* ---- billing ---- */}
      <GlassCard glow>
        <div className="flex items-center gap-2">
          <CreditCard className="h-4 w-4 text-accent-soft" />
          <SectionTitle title="Stripe billing" sub="Usage-based credit metering — enrichment debits, top-ups and plan cycles." />
        </div>
        <div className="mt-5 grid gap-4 md:grid-cols-4">
          <div className="rounded-xl border border-hairline bg-white/[0.02] p-4">
            <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">Current plan</p>
            <p className="mt-1 text-2xl font-semibold capitalize text-gradient">{billing.plan_tier}</p>
          </div>
          <div className="rounded-xl border border-hairline bg-white/[0.02] p-4">
            <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">Credit balance</p>
            <p className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white"><Coins className="h-5 w-5 text-amber-300" />{billing.credit_balance.toLocaleString()}</p>
          </div>
          <div className="rounded-xl border border-hairline bg-white/[0.02] p-4">
            <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">Used (30d)</p>
            <p className="mt-1 text-2xl font-semibold text-zinc-200">{billing.usage_30d.toLocaleString()}</p>
          </div>
          <div className="rounded-xl border border-hairline bg-white/[0.02] p-4">
            <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">Stripe customer</p>
            <p className="mt-1 truncate font-mono text-sm text-zinc-300">{billing.stripe_customer_id ?? "not linked"}</p>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap gap-3">
          {TIERS.map((t) => (
            <GlowButton key={t} variant={billing.plan_tier === t ? "primary" : "ghost"} className="px-4 py-2 text-sm capitalize"
              onClick={async () => {
                setBillingMsg("");
                const r = await api.checkout(t);
                if (r.checkout_url) window.open(r.checkout_url, "_blank");
                else if (getToken()) setBillingMsg("Stripe checkout unavailable — the API has no Stripe keys configured (STRIPE_SECRET_KEY + tier price IDs in backend/.env).");
                refresh();
              }}>
              {t} — ${t === "starter" ? 199 : t === "pro" ? 499 : 999}/mo
            </GlowButton>
          ))}
          <GlowButton variant="ghost" className="px-4 py-2 text-sm"
            onClick={async () => {
              setBillingMsg("");
              const r = await api.topup(1000);
              if (r.checkout_url) window.open(r.checkout_url, "_blank");
              else if (getToken()) setBillingMsg("Stripe checkout unavailable — the API has no Stripe keys configured (STRIPE_SECRET_KEY in backend/.env).");
              refresh();
            }}>
            <Coins className="h-4 w-4" /> Top up 1,000 credits
          </GlowButton>
          <GlowButton variant="ghost" className="px-4 py-2 text-sm"
            onClick={async () => {
              setBillingMsg("");
              try {
                const r = await api.sendInvoice(1500, "CogniReach retainer / performance fee");
                if (r.hosted_url) { window.open(r.hosted_url, "_blank"); setBillingMsg(`Invoice ${r.invoice_id} sent to your billing email.`); }
              } catch {
                if (getToken()) setBillingMsg("Invoice failed — Stripe keys must be configured and a Stripe customer exists (run a checkout first).");
              }
            }}>
            <FileText className="h-4 w-4" /> Send $1,500 invoice
          </GlowButton>
        </div>
        {billingMsg && <p className="mt-3 text-xs text-amber-300">{billingMsg}</p>}
      </GlassCard>
    </div>
  );
}
