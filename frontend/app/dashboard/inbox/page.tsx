"use client";
import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { CheckCheck, Download, Inbox as InboxIcon, RefreshCw, Send, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import type { InboxMessage } from "@/lib/types";
import { Badge, GlassCard, GlowButton, SectionTitle } from "@/components/ui";

const SENTIMENT_TONE: Record<string, "green" | "amber" | "red" | "cyan" | "zinc"> = {
  POSITIVE: "green", INFO_REQUESTED: "cyan", OBJECTION: "amber",
  NOT_INTERESTED: "red", OUT_OF_OFFICE: "zinc", NEUTRAL: "zinc",
};

export default function InboxPage() {
  const [messages, setMessages] = useState<InboxMessage[]>([]);
  const [sel, setSel] = useState<InboxMessage | null>(null);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [reply, setReply] = useState("");
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [exporting, setExporting] = useState(false);

  const refresh = () => api.inbox(unreadOnly).then((m) => {
    setMessages(m);
    if (sel) setSel(m.find((x) => x.id === sel.id) ?? sel);
  });
  useEffect(() => { refresh(); }, [unreadOnly]);

  const open = async (m: InboxMessage) => {
    setSel(m);
    setReply(m.ai_draft ?? "");
    setSent(false);
    if (!m.is_read) await api.markRead(m.id).then(refresh);
  };

  const genDraft = async () => {
    if (!sel) return;
    setDrafting(true);
    try {
      const { draft } = await api.draftReply(sel.id);
      setSel({ ...sel, ai_draft: draft });
      setReply(draft);
    } finally {
      setDrafting(false);
    }
  };

  const sendReply = async () => {
    if (!sel || !reply.trim()) return;
    setSending(true);
    try {
      await api.sendReply(sel.id, { body: reply, subject: sel.subject ?? undefined });
      setSent(true);
      refresh();
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <SectionTitle eyebrow="Revenue desk" title="Reply inbox" sub="Every inbound reply lands here — sequences are already paused by the circuit breaker." />
        <div className="flex items-center gap-2">
          <button
            onClick={() => setUnreadOnly((v) => !v)}
            className={`rounded-full border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider transition ${
              unreadOnly ? "border-accent/50 bg-accent/15 text-white" : "border-hairline text-zinc-500"}`}
          >
            Unread only
          </button>
          <GlowButton
            variant="ghost" className="px-3 py-1.5 text-xs"
            disabled={exporting || messages.length === 0}
            onClick={async () => {
              setExporting(true);
              try { await api.exportInboxCsv(); } finally { setExporting(false); }
            }}
          >
            <Download className="h-3.5 w-3.5" /> {exporting ? "Exporting…" : "Export CSV"}
          </GlowButton>
          <GlowButton variant="ghost" className="px-3 py-1.5 text-xs" onClick={refresh}>
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </GlowButton>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        {/* message list */}
        <GlassCard className="max-h-[70vh] overflow-y-auto p-2">
          {messages.length === 0 && (
            <p className="p-6 text-center text-xs text-zinc-500">No replies yet — the circuit breaker files them here the moment a lead writes back.</p>
          )}
          {messages.map((m) => (
            <button
              key={m.id} onClick={() => open(m)}
              className={`mb-1.5 w-full rounded-xl border px-3.5 py-3 text-left transition ${
                sel?.id === m.id ? "border-accent/40 bg-accent/10" : "border-transparent hover:bg-white/[0.04]"}`}
            >
              <div className="flex items-center justify-between gap-2">
                <p className="truncate text-sm font-medium text-zinc-100">
                  {!m.is_read && <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-accent-soft align-middle" />}
                  {m.lead_name || m.from_addr || "Unknown"}
                </p>
                {m.sentiment_label && <Badge tone={SENTIMENT_TONE[m.sentiment_label] ?? "zinc"}>{m.sentiment_label.toLowerCase().replace(/_/g, " ")}</Badge>}
              </div>
              <p className="mt-0.5 truncate text-xs text-zinc-500">{m.company_name} · {m.subject || m.body.slice(0, 60)}</p>
              <p className="mt-1 font-mono text-[10px] text-zinc-600">{new Date(m.created_at).toLocaleString()}</p>
            </button>
          ))}
        </GlassCard>

        {/* detail */}
        <GlassCard glow className="min-h-[50vh]">
          <AnimatePresence mode="wait">
            {!sel ? (
              <motion.div key="empty" className="flex h-full min-h-[40vh] flex-col items-center justify-center text-zinc-600">
                <InboxIcon className="mb-3 h-8 w-8" />
                <p className="text-sm">Select a reply to review and respond.</p>
              </motion.div>
            ) : (
              <motion.div key={sel.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="space-y-4">
                <div className="flex items-start justify-between gap-3 border-b border-hairline pb-4">
                  <div>
                    <p className="text-sm font-medium text-white">{sel.lead_name || sel.from_addr}</p>
                    <p className="font-mono text-[10px] text-zinc-500">{sel.company_name} · {sel.channel} · {new Date(sel.created_at).toLocaleString()}</p>
                    {sel.subject && <p className="mt-1 text-xs text-zinc-400">Re: {sel.subject}</p>}
                  </div>
                  {sel.sentiment_label && <Badge tone={SENTIMENT_TONE[sel.sentiment_label] ?? "zinc"}>{sel.sentiment_label.toLowerCase().replace(/_/g, " ")}</Badge>}
                </div>

                <div className="rounded-xl border border-hairline bg-void/60 p-4">
                  <p className="whitespace-pre-wrap text-sm leading-relaxed text-zinc-300">{sel.body}</p>
                </div>

                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <p className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">Your reply</p>
                    <GlowButton variant="ghost" className="px-3 py-1 text-xs" onClick={genDraft} disabled={drafting}>
                      <Sparkles className="h-3.5 w-3.5" /> {drafting ? "Drafting…" : sel.ai_draft ? "Regenerate AI draft" : "Draft with AI"}
                    </GlowButton>
                  </div>
                  <textarea
                    rows={7} value={reply} onChange={(e) => setReply(e.target.value)}
                    placeholder="Write a reply, or let the agent draft one grounded in the lead's dossier…"
                    className="w-full rounded-xl border border-hairline bg-white/[0.04] p-3.5 text-sm text-zinc-200 outline-none focus:border-accent/60"
                  />
                  <div className="flex items-center justify-between">
                    <p className="font-mono text-[10px] text-zinc-600">
                      {sel.ai_draft ? "AI draft loaded — review before sending." : "Replies go out through your sending domain with the suppression footer."}
                    </p>
                    <GlowButton onClick={sendReply} disabled={sending || sent || !reply.trim()} className="px-4 py-2 text-sm">
                      {sent ? <><CheckCheck className="h-4 w-4" /> Sent</> : <><Send className="h-4 w-4" /> {sending ? "Sending…" : "Send reply"}</>}
                    </GlowButton>
                  </div>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </GlassCard>
      </div>
    </div>
  );
}
