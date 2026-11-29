import Link from "next/link";
import { ArrowLeft } from "lucide-react";

const SECTIONS: [string, string][] = [
  ["Data we process", "CogniReach AI processes business contact data (names, titles, corporate emails, company information, public web signals) on behalf of each customer workspace, plus account data you provide at registration. Customers act as data controllers; CogniReach AI acts as a data processor."],
  ["How data is used", "Lead data is used solely to provide the service: enrichment, reasoning, pitch generation, and outreach execution for your workspace. We do not sell tenant data or share it across tenants. Each workspace is isolated at the database level with row-level security."],
  ["Third-party processors", "Depending on the integrations you configure, data may pass through: LLM providers (OpenAI/Anthropic), licensed B2B data providers (Apollo, People Data Labs — under your own API keys and license terms), email delivery (Resend/SMTP/Instantly), and payment processing (Stripe). Each is bound by its own data-processing terms."],
  ["Credentials vault", "Secrets you store (API keys, session tokens, SMTP credentials) are encrypted with AES-256-GCM using a per-tenant key derived via HKDF. Secrets are write-only — they are never returned to the UI or API after storage."],
  ["Retention & deletion", "Lead records are deduplicated on a 90-day rolling window. You may delete leads, campaigns, or your workspace at any time; deletion cascades to intelligence, pitches, and engagement logs. Backups purge on the schedule documented in our DPA."],
  ["Data subject rights", "Leads can opt out via the unsubscribe link present in every outbound email (RFC 8058 one-click). Opted-out leads are marked unsubscribed and all pending sends are cancelled immediately. For access/erasure requests, contact the customer (controller) or privacy@cognireach.ai."],
  ["Security", "JWT session auth, per-tenant row-level security, encrypted credential storage, rate-limited auth endpoints, and signed webhooks. Report vulnerabilities to security@cognireach.ai."],
];

export default function PrivacyPage() {
  return (
    <main className="min-h-screen bg-void">
      <div className="pointer-events-none fixed inset-0 bg-radial-fade" />
      <div className="relative z-10 mx-auto max-w-3xl px-6 py-16">
        <Link href="/" className="inline-flex items-center gap-2 text-sm text-zinc-400 transition hover:text-white">
          <ArrowLeft className="h-4 w-4" /> Back
        </Link>
        <h1 className="mt-8 text-4xl font-semibold tracking-tight">Privacy Policy</h1>
        <p className="mt-2 text-sm text-zinc-500">Last updated: September 2026</p>
        <div className="mt-10 space-y-8">
          {SECTIONS.map(([title, body]) => (
            <section key={title}>
              <h2 className="text-lg font-medium text-white">{title}</h2>
              <p className="mt-2 text-sm leading-relaxed text-zinc-400">{body}</p>
            </section>
          ))}
        </div>
        <p className="mt-12 border-t border-hairline pt-6 font-mono text-[10px] uppercase tracking-widest text-zinc-600">
          This template is a starting point — have counsel review before production launch.
        </p>
      </div>
    </main>
  );
}
