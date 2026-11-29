"use client";
import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { ShieldCheck, ShieldOff, Trash2, UserPlus } from "lucide-react";
import { api } from "@/lib/api";
import type { SuppressionEntry, TeamInvite, TeamMember } from "@/lib/types";
import { Badge, GlassCard, GlowButton, Input, SectionTitle, Select } from "@/components/ui";

export default function SettingsPage() {
  const [hitl, setHitl] = useState(true);
  const [postal, setPostal] = useState("");
  const [postalSaved, setPostalSaved] = useState(false);
  const [members, setMembers] = useState<TeamMember[]>([]);
  const [invites, setInvites] = useState<TeamInvite[]>([]);
  const [inviteForm, setInviteForm] = useState({ email: "", role: "member" });
  const [suppression, setSuppression] = useState<SuppressionEntry[]>([]);
  const [suppValue, setSuppValue] = useState("");

  const refresh = () => {
    api.teamMembers().then(setMembers);
    api.teamInvites().then(setInvites);
    api.suppressionList().then(setSuppression);
  };
  useEffect(() => {
    refresh();
    api.tenantSettings().then((s) => {
      setHitl(s.hitl_mode);
      setPostal(s.postal_address);
    });
  }, []);

  return (
    <div className="space-y-6">
      <SectionTitle eyebrow="Workspace" title="Settings" sub="Workspace-level controls — autonomy, compliance, team access and the never-contact registry." />

      <div className="grid gap-6 xl:grid-cols-2">
        <div className="space-y-6">
          {/* ---- HITL toggle ---- */}
          <GlassCard>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-emerald-300" />
                <SectionTitle title="Autonomy level" sub="HITL routes every pitch to the approval drawer." />
              </div>
              <button
                onClick={async () => { const v = !hitl; setHitl(v); await api.updateTenant({ hitl_mode: v }); }}
                className={`relative h-7 w-14 rounded-full border transition ${hitl ? "border-amber-400/40 bg-amber-400/15" : "border-emerald-400/40 bg-emerald-400/15"}`}
              >
                <motion.span
                  layout
                  className={`absolute top-0.5 h-5.5 w-5.5 rounded-full ${hitl ? "left-1 bg-amber-300" : "left-[30px] bg-emerald-300"}`}
                  style={{ height: 22, width: 22 }}
                />
              </button>
            </div>
            <p className="mt-3 font-mono text-xs text-zinc-400">
              {hitl ? "HITL MODE — every pitch requires human approval before dispatch." : "AUTONOMOUS — approved by agents, dispatched on humanized schedule."}
            </p>
          </GlassCard>

          {/* ---- compliance ---- */}
          <GlassCard>
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-cyan-300" />
              <SectionTitle title="CAN-SPAM compliance" sub="US law requires a physical postal address in every commercial email." />
            </div>
            <div className="mt-3 space-y-2">
              <Input
                value={postal}
                onChange={(e) => { setPostal(e.target.value); setPostalSaved(false); }}
                placeholder="123 Main St, New York, NY 10001 (or registered PO box)"
              />
              <GlowButton
                variant="ghost" className="px-3 py-1.5 text-xs"
                disabled={!postal.trim()}
                onClick={async () => {
                  await api.updateTenant({ postal_address: postal.trim() });
                  setPostalSaved(true);
                }}
              >
                {postalSaved ? "Saved — included in every footer" : "Save address"}
              </GlowButton>
              <p className="font-mono text-[10px] text-zinc-600">
                A registered PO box or virtual mailbox address is legally valid.
              </p>
            </div>
          </GlassCard>

          {/* suppression */}
          <GlassCard>
            <div className="flex items-center gap-2">
              <ShieldOff className="h-4 w-4 text-red-300" />
              <SectionTitle title="Suppression list" sub="Never-contact registry — unsubscribes, bounces and complaints land here automatically." />
            </div>
            <div className="mt-4 max-h-56 space-y-2 overflow-y-auto">
              {suppression.length === 0 && <p className="py-3 text-center text-xs text-zinc-500">Empty — good. Entries appear automatically on bounce/complaint/unsubscribe.</p>}
              {suppression.map((s) => (
                <div key={s.id} className="flex items-center justify-between rounded-xl border border-hairline bg-white/[0.02] px-3.5 py-2">
                  <div>
                    <p className="font-mono text-xs text-zinc-200">{s.value}</p>
                    <p className="font-mono text-[10px] text-zinc-500">{s.kind} · {s.reason}{s.source ? ` · via ${s.source}` : ""}</p>
                  </div>
                  <button onClick={async () => { await api.deleteSuppression(s.id); refresh(); }} className="text-zinc-500 hover:text-red-300">
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
            <div className="mt-4 flex gap-2 border-t border-hairline pt-4">
              <Input placeholder="email@domain.com or entire-domain.com" value={suppValue} onChange={(e) => setSuppValue(e.target.value)} />
              <GlowButton variant="ghost" className="shrink-0 px-3 py-1.5 text-xs" onClick={async () => {
                if (!suppValue.trim()) return;
                await api.addSuppression({ value: suppValue.trim(), reason: "manual" });
                setSuppValue("");
                refresh();
              }}>
                <ShieldOff className="h-3.5 w-3.5" /> Block
              </GlowButton>
            </div>
          </GlassCard>
        </div>

        {/* team */}
        <GlassCard>
          <div className="flex items-center gap-2">
            <UserPlus className="h-4 w-4 text-accent-soft" />
            <SectionTitle title="Team & roles" sub="admin manages workspace · member runs campaigns · viewer is read-only." />
          </div>
          <div className="mt-4 space-y-2">
            {members.map((m) => (
              <div key={m.id} className="flex items-center justify-between rounded-xl border border-hairline bg-white/[0.02] px-3.5 py-2.5">
                <div>
                  <p className="text-sm text-zinc-200">{m.full_name || m.email}</p>
                  <p className="font-mono text-[10px] text-zinc-500">{m.email}</p>
                </div>
                <div className="flex items-center gap-2">
                  <Select value={m.role} className="w-28 py-1 text-xs" onChange={async (e) => { await api.updateMemberRole(m.id, e.target.value); refresh(); }}>
                    {["admin", "member", "viewer"].map((r) => <option key={r} value={r}>{r}</option>)}
                  </Select>
                  <button onClick={async () => { await api.removeMember(m.id).catch(() => {}); refresh(); }} className="text-zinc-500 hover:text-red-300">
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
            {invites.map((i) => (
              <div key={i.id} className="flex items-center justify-between rounded-xl border border-dashed border-hairline bg-white/[0.01] px-3.5 py-2.5">
                <p className="text-sm text-zinc-400">{i.email}</p>
                <Badge tone="amber">invited · {i.role}</Badge>
              </div>
            ))}
          </div>
          <div className="mt-4 flex gap-2 border-t border-hairline pt-4">
            <Input placeholder="teammate@company.com" value={inviteForm.email} onChange={(e) => setInviteForm({ ...inviteForm, email: e.target.value })} />
            <Select value={inviteForm.role} className="w-28" onChange={(e) => setInviteForm({ ...inviteForm, role: e.target.value })}>
              {["member", "viewer", "admin"].map((r) => <option key={r} value={r}>{r}</option>)}
            </Select>
            <GlowButton variant="ghost" className="shrink-0 px-3 py-1.5 text-xs" onClick={async () => {
              if (!inviteForm.email.trim()) return;
              await api.inviteMember(inviteForm);
              setInviteForm({ email: "", role: "member" });
              refresh();
            }}>
              <UserPlus className="h-3.5 w-3.5" /> Invite
            </GlowButton>
          </div>
        </GlassCard>
      </div>
    </div>
  );
}
