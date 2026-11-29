"use client";
/** HITL approval drawer — pending pitches awaiting a human decision. */
import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Check, Inbox, Pencil, Send, X } from "lucide-react";
import { api } from "@/lib/api";
import type { Pitch } from "@/lib/types";
import { Badge, GlowButton, Textarea } from "@/components/ui";

export function ApprovalDrawer() {
  const [pitches, setPitches] = useState<Pitch[]>([]);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);

  const refresh = () => api.pendingPitches().then(setPitches);
  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 15000);
    return () => clearInterval(t);
  }, []);

  const act = async (fn: () => Promise<unknown>) => {
    setError(null);
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : "Action failed"); }
    finally { refresh(); }
  };

  return (
    <div className="glass flex flex-col">
      <div className="flex items-center justify-between border-b border-hairline px-4 py-3">
        <div className="flex items-center gap-2">
          <Inbox className="h-4 w-4 text-amber-300" />
          <span className="text-sm font-medium">Approval Drawer</span>
          <Badge tone="amber">{pitches.length} pending</Badge>
        </div>
        <span className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">HITL mode</span>
      </div>
      {error && (
        <div className="border-b border-red-400/30 bg-red-400/10 px-4 py-2 text-xs text-red-300">
          {error}
        </div>
      )}
      <div className="max-h-96 space-y-3 overflow-y-auto p-4">
        <AnimatePresence initial={false}>
          {pitches.length === 0 && (
            <p className="py-8 text-center text-sm text-zinc-500">Queue clear — no pitches awaiting review.</p>
          )}
          {pitches.map((p) => (
            <motion.div
              key={p.id}
              layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, x: 24 }}
              className="rounded-xl border border-hairline bg-white/[0.03] p-4"
            >
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm font-medium text-white">{p.lead_name ?? "Lead"} <span className="text-zinc-500">· {p.company_name}</span></p>
                  <p className="mt-0.5 font-mono text-[10px] uppercase tracking-wider text-zinc-500">{p.channel.replace(/_/g, " ")} · step {p.step}</p>
                </div>
                <Badge tone="violet">AI draft</Badge>
              </div>
              {editing === p.id ? (
                <div className="mt-3 space-y-2">
                  <Textarea rows={6} value={draft} onChange={(e) => setDraft(e.target.value)} className="font-mono text-xs" />
                  <div className="flex gap-2">
                    <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => act(async () => { await api.editPitch(p.id, { full_body_text: draft }); setEditing(null); })}>
                      Save edit
                    </GlowButton>
                    <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => setEditing(null)}>Cancel</GlowButton>
                  </div>
                </div>
              ) : (
                <p className="mt-3 whitespace-pre-wrap text-[13px] leading-relaxed text-zinc-300">{p.full_body_text}</p>
              )}
              {editing !== p.id && (
                <div className="mt-3 flex items-center gap-2">
                  <GlowButton className="px-3 py-1.5 text-xs" onClick={() => act(() => api.approvePitch(p.id))}>
                    <Check className="h-3.5 w-3.5" /> Approve & schedule
                  </GlowButton>
                  <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => { setEditing(p.id); setDraft(p.full_body_text); }}>
                    <Pencil className="h-3.5 w-3.5" /> Edit
                  </GlowButton>
                  <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => act(() => api.dispatchNow(p.id))}>
                    <Send className="h-3.5 w-3.5" /> Send now
                  </GlowButton>
                  <GlowButton variant="danger" className="px-3 py-1.5 text-xs" onClick={() => act(() => api.rejectPitch(p.id))}>
                    <X className="h-3.5 w-3.5" />
                  </GlowButton>
                </div>
              )}
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </div>
  );
}
