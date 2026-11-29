"use client";
import { useEffect, useState } from "react";
import { Activity, CheckCircle2, MailWarning, ShieldCheck, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import type { DeliverabilityReport, DomainCheck, SequenceStepStat } from "@/lib/types";
import { Badge, GlassCard, GlowButton, Input, SectionTitle } from "@/components/ui";

function DnsRow({ label, ok }: { label: string; ok: boolean }) {
  return (
    <div className="flex items-center justify-between rounded-lg border border-hairline bg-white/[0.02] px-3.5 py-2.5">
      <span className="font-mono text-xs uppercase tracking-wider text-zinc-400">{label}</span>
      {ok
        ? <span className="flex items-center gap-1.5 text-xs text-emerald-300"><CheckCircle2 className="h-3.5 w-3.5" /> pass</span>
        : <span className="flex items-center gap-1.5 text-xs text-red-300"><XCircle className="h-3.5 w-3.5" /> missing</span>}
    </div>
  );
}

export default function DeliverabilityPage() {
  const [report, setReport] = useState<DeliverabilityReport | null>(null);
  const [steps, setSteps] = useState<SequenceStepStat[]>([]);
  const [domain, setDomain] = useState("");
  const [check, setCheck] = useState<DomainCheck | null>(null);
  const [checking, setChecking] = useState(false);
  const [checkErr, setCheckErr] = useState("");

  const refresh = () => {
    api.deliverability(30).then(setReport);
    api.sequenceStats().then(setSteps);
  };
  useEffect(() => { refresh(); }, []);

  const runCheck = async () => {
    if (!domain.trim()) return;
    setChecking(true);
    setCheckErr("");
    try {
      setCheck(await api.domainCheck(domain.trim()));
    } catch (e) {
      setCheckErr(e instanceof Error ? e.message : "Check failed");
      setCheck(null);
    } finally {
      setChecking(false);
    }
  };

  const stat = (label: string, value: string | number, accent = "") => (
    <div className="rounded-xl border border-hairline bg-white/[0.02] p-4">
      <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">{label}</p>
      <p className={`mt-1 text-2xl font-semibold ${accent || "text-white"}`}>{value}</p>
    </div>
  );

  return (
    <div className="space-y-6">
      <SectionTitle eyebrow="Sender reputation" title="Deliverability" sub="Bounce/complaint hygiene, per-mailbox health, and DNS authentication for your sending domain." />

      {/* aggregate */}
      <div className="grid gap-4 md:grid-cols-5">
        {stat("Sent (30d)", report?.total_sent ?? 0)}
        {stat("Open rate", `${report?.open_rate ?? 0}%`, "text-cyan-300")}
        {stat("Reply rate", `${report?.reply_rate ?? 0}%`, "text-emerald-300")}
        {stat("Bounce rate", `${report?.bounce_rate ?? 0}%`, (report?.bounce_rate ?? 0) > 3 ? "text-red-300" : "text-emerald-300")}
        {stat("Bounced", report?.bounced ?? 0, (report?.bounced ?? 0) > 0 ? "text-amber-300" : "")}
      </div>
      {(report?.bounce_rate ?? 0) > 3 && (
        <div className="flex items-center gap-3 rounded-xl border border-red-400/30 bg-red-400/10 p-3.5 text-sm text-red-200">
          <MailWarning className="h-4 w-4 shrink-0" />
          Bounce rate above 3% — pause the campaign and prune unverified leads before ISPs throttle your domain.
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* per-mailbox health */}
        <GlassCard glow>
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-accent-soft" />
            <SectionTitle title="Mailbox health" sub="Rotation pool — sends are spread across active mailboxes under their daily caps." />
          </div>
          <div className="mt-4 space-y-2">
            {(report?.mailboxes ?? []).length === 0 && (
              <p className="py-6 text-center text-xs text-zinc-500">No sends yet — mailbox stats appear after the first dispatch.</p>
            )}
            {(report?.mailboxes ?? []).map((m) => (
              <div key={m.mailbox_id ?? "default"} className="rounded-xl border border-hairline bg-white/[0.02] px-4 py-3">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-sm font-medium text-zinc-100">{m.label}</p>
                    <p className="font-mono text-[10px] text-zinc-500">{m.email_address ?? "platform default sender"}</p>
                  </div>
                  <Badge tone={m.bounce_rate > 3 ? "red" : m.bounce_rate > 0 ? "amber" : "green"}>
                    {m.bounce_rate}% bounce
                  </Badge>
                </div>
                <div className="mt-2 grid grid-cols-4 gap-2 font-mono text-[10px] text-zinc-500">
                  <span>{m.sent} sent</span><span>{m.delivered} delivered</span>
                  <span>{m.bounced} bounced</span><span>{m.replied} replied</span>
                </div>
              </div>
            ))}
          </div>
        </GlassCard>

        {/* DNS pre-flight */}
        <GlassCard>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-emerald-300" />
            <SectionTitle title="Domain pre-flight" sub="SPF, DKIM, DMARC and MX — checked before a single email leaves." />
          </div>
          <div className="mt-4 flex gap-2">
            <Input value={domain} onChange={(e) => setDomain(e.target.value)}
                   placeholder="yourdomain.com (defaults to your sending domain)"
                   onKeyDown={(e) => e.key === "Enter" && runCheck()} />
            <GlowButton onClick={runCheck} disabled={checking} className="shrink-0 px-4 py-2 text-sm">
              {checking ? "Checking…" : "Check"}
            </GlowButton>
          </div>
          {checkErr && <p className="mt-3 text-xs text-red-300">{checkErr}</p>}
          {check && (
            <div className="mt-4 space-y-2">
              <div className="flex items-center justify-between">
                <p className="font-mono text-xs text-zinc-400">{check.domain}</p>
                <Badge tone={check.healthy ? "green" : "amber"}>{check.healthy ? "send-ready" : "needs records"}</Badge>
              </div>
              <DnsRow label="MX records" ok={check.mx} />
              <DnsRow label="SPF" ok={check.spf} />
              <DnsRow label="DKIM" ok={check.dkim} />
              <DnsRow label="DMARC" ok={check.dmarc} />
              {check.notes.length > 0 && (
                <div className="rounded-lg border border-hairline bg-void/60 p-3">
                  {check.notes.map((n, i) => <p key={i} className="font-mono text-[10px] text-zinc-500">· {n}</p>)}
                </div>
              )}
            </div>
          )}
        </GlassCard>
      </div>

      {/* per-step / variant performance */}
      <GlassCard>
        <SectionTitle title="Sequence step performance" sub="Per-step and A/B variant reply rates — the engine picks winners." />
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-hairline font-mono text-[10px] uppercase tracking-wider text-zinc-500">
                <th className="pb-2 pr-4">Step</th><th className="pb-2 pr-4">Channel</th>
                <th className="pb-2 pr-4">Variant</th><th className="pb-2 pr-4">Sent</th>
                <th className="pb-2 pr-4">Opened</th><th className="pb-2 pr-4">Replied</th>
                <th className="pb-2">Reply rate</th>
              </tr>
            </thead>
            <tbody>
              {steps.length === 0 && (
                <tr><td colSpan={7} className="py-6 text-center text-xs text-zinc-500">No dispatch data yet.</td></tr>
              )}
              {steps.map((s, i) => (
                <tr key={i} className="border-b border-hairline/50 text-zinc-300">
                  <td className="py-2.5 pr-4 font-mono">{s.step}</td>
                  <td className="py-2.5 pr-4">{s.channel.replace(/_/g, " ")}</td>
                  <td className="py-2.5 pr-4"><Badge tone={s.variant === "A" ? "cyan" : "amber"}>{s.variant}</Badge></td>
                  <td className="py-2.5 pr-4">{s.sent}</td>
                  <td className="py-2.5 pr-4">{s.opened}</td>
                  <td className="py-2.5 pr-4">{s.replied}</td>
                  <td className="py-2.5 font-mono">{s.reply_rate}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </GlassCard>
    </div>
  );
}
