import Link from "next/link";
import {
  ArrowLeft, CalendarCheck, FileDown, FileUp, Globe, KeyRound, Linkedin, Mail,
  ShieldCheck, Zap,
} from "lucide-react";
import { GlassCard, SectionTitle } from "@/components/ui";

const SECTIONS = [
  {
    icon: Mail,
    title: "Connect a sending mailbox",
    body: [
      "Settings → Sending mailboxes → Add mailbox.",
      "Best practice: buy a secondary domain (getacme.com — never your main corporate domain) and create 2–3 mailboxes on Google Workspace or Microsoft 365.",
      "Gmail: enable 2FA, then create an App Password (myaccount.google.com/apppasswords). Use smtp.gmail.com :587.",
      "Generic SMTP: host, port, username, password — stored encrypted in the per-tenant vault.",
      "Add several mailboxes — rotation spreads volume and protects sender reputation.",
    ],
  },
  {
    icon: ShieldCheck,
    title: "Warm up before you send",
    body: [
      "New domains and mailboxes need 2–4 weeks of gradual volume.",
      "Start at 10–20 emails/day per mailbox; the platform enforces per-mailbox daily caps automatically.",
      "Publish SPF, DKIM and DMARC on your sending domain — check Settings → Domain health.",
      "Keep bounce rate under 3% — the built-in MX verification gate rejects undeliverable addresses before sending.",
    ],
  },
  {
    icon: FileUp,
    title: "Import leads (CSV)",
    body: [
      "Campaigns → your campaign → Upload CSV.",
      "Headers: Email, First, Last, Company, Title, Website — extra columns are kept as lead metadata.",
      "Leads are deduplicated across your workspace and checked against the suppression list automatically.",
      "API ingest is also available at POST /api/public/v1/leads with a crk_ API key.",
    ],
  },
  {
    icon: CalendarCheck,
    title: "Track booked meetings (Calendly)",
    body: [
      "Calendly → Integrations → Webhooks → subscribe to invitee.created and invitee.canceled.",
      "Endpoint: POST {api_base}/api/v1/webhooks/calendly",
      "Set the signing key in your workspace environment as CALENDLY_WEBHOOK_KEY — payloads are HMAC-verified.",
      "A booking halts all pending outreach to that lead in under 3 seconds, logs BOOKED_CALL, and notifies admins.",
      "Meetings appear in Leads → Meeting lifecycle: Booked → Attended → Closed / No-Show.",
    ],
  },
  {
    icon: Globe,
    title: "Custom tracking domain",
    body: [
      "Open/click tracking can run on your own domain for better deliverability.",
      "Create a CNAME record: track.yourdomain.com → your CogniReach API host.",
      "Set tracking_domain in tenant settings — links are rewritten automatically and unsubscribe links stay untouched.",
      "Opens feed a 1×1 pixel endpoint; clicks are validated 302 redirects — both dedupe repeat events.",
    ],
  },
  {
    icon: Linkedin,
    title: "LinkedIn outreach (Unipile)",
    body: [
      "LinkedIn connect / message / InMail steps run through Unipile — create an account at unipile.com and connect your LinkedIn profile there.",
      "Store the Unipile account id in Settings → Credentials as a linkedin_session credential labelled 'unipile_account' — it lives encrypted in the vault.",
      "If a connection request isn't accepted, the sequence automatically falls back to cold email — the multi-channel cascade handles it.",
      "Daily LinkedIn caps are enforced per campaign to keep accounts safe.",
    ],
  },
  {
    icon: Zap,
    title: "Billing & webhooks",
    body: [
      "Plans are managed in Settings → Billing via Stripe Checkout; credit top-ups are separate one-off checkouts.",
      "Point your Stripe webhook at POST {api_base}/api/v1/webhooks/stripe and set STRIPE_WEBHOOK_SECRET.",
      "High-ticket invoicing: Settings → Billing → Send invoice — Stripe-hosted, emailed to your billing contact.",
      "Outbound webhooks (Slack, HubSpot, Zapier) are configured under Settings → Webhooks.",
    ],
  },
  {
    icon: KeyRound,
    title: "API keys",
    body: [
      "Settings → API keys → Create key. Keys start with crk_ and are shown once.",
      "Send as Authorization: Bearer crk_… or X-API-Key on /api/public/v1 endpoints.",
      "Use them for lead ingest, visitor deanonymization webhooks, and the Chrome extension.",
    ],
  },
];

export default function DocsPage() {
  return (
    <main className="min-h-screen bg-void">
      <div className="pointer-events-none fixed inset-0 bg-radial-fade" />
      <div className="relative mx-auto max-w-3xl px-6 py-16">
        <Link href="/" className="inline-flex items-center gap-2 font-mono text-xs text-zinc-500 transition hover:text-zinc-300">
          <ArrowLeft className="h-3.5 w-3.5" /> cognireach.ai
        </Link>
        <SectionTitle
          eyebrow="Setup guide"
          title="From signup to first send"
          sub="Everything a new workspace needs — no sales call required."
        />
        <a
          href="/CogniReach-User-Manual.pdf"
          download
          className="mt-6 flex items-center gap-3 rounded-xl border border-violet-500/30 bg-violet-500/10 px-4 py-3 text-sm text-violet-200 transition hover:border-violet-400/60 hover:bg-violet-500/20"
        >
          <FileDown className="h-4 w-4 shrink-0" />
          Download the full user manual (PDF)
        </a>
        <div className="mt-10 space-y-5">
          {SECTIONS.map((s) => (
            <GlassCard key={s.title}>
              <div className="flex items-center gap-3">
                <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-violet-500/15 text-violet-300">
                  <s.icon className="h-4 w-4" />
                </span>
                <h2 className="text-base font-semibold text-zinc-100">{s.title}</h2>
              </div>
              <ul className="mt-4 space-y-2">
                {s.body.map((line, i) => (
                  <li key={i} className="flex items-start gap-2.5 text-[13px] leading-relaxed text-zinc-400">
                    <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-violet-400/60" />
                    <span>{line}</span>
                  </li>
                ))}
              </ul>
            </GlassCard>
          ))}
        </div>
        <p className="mt-10 text-center text-xs text-zinc-600">
          Need help? <a href="mailto:support@cognireach.ai" className="text-violet-300 underline underline-offset-4">support@cognireach.ai</a>
        </p>
      </div>
    </main>
  );
}
