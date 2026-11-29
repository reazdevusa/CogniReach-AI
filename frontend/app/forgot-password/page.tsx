"use client";
import Link from "next/link";
import { useState } from "react";
import { Check, Mail } from "lucide-react";
import { api } from "@/lib/api";
import { AuthShell } from "@/components/auth-shell";
import { GlowButton, Input } from "@/components/ui";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.forgotPassword(email);
      setSent(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Reset password" sub="We'll email you a secure reset link.">
      {sent ? (
        <div className="space-y-4">
          <div className="flex items-center gap-3 rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-4 text-sm text-emerald-300">
            <Check className="h-4 w-4 shrink-0" />
            If an account exists for {email}, a reset link is on its way.
          </div>
          <Link href="/login" className="block text-center text-xs text-accent-soft transition hover:text-white">
            Back to sign in
          </Link>
        </div>
      ) : (
        <div className="space-y-3">
          <label className="block space-y-1.5">
            <span className="text-xs text-zinc-400">Work email</span>
            <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                   onKeyDown={(e) => e.key === "Enter" && submit()} placeholder="you@company.com" />
          </label>
          {error && (
            <p className="rounded-lg border border-red-400/30 bg-red-400/10 px-3 py-2 text-xs text-red-300">{error}</p>
          )}
          <GlowButton onClick={submit} disabled={busy || !email} className="w-full py-2.5">
            <Mail className="h-4 w-4" /> {busy ? "Sending…" : "Send reset link"}
          </GlowButton>
          <Link href="/login" className="block pt-1 text-center text-xs text-zinc-400 transition hover:text-white">
            Back to sign in
          </Link>
        </div>
      )}
    </AuthShell>
  );
}
