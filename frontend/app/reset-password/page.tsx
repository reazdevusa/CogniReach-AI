"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Check, KeyRound } from "lucide-react";
import { api } from "@/lib/api";
import { AuthShell } from "@/components/auth-shell";
import { GlowButton, PasswordInput } from "@/components/ui";

function ResetForm() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.resetPassword(token, password);
      setDone(true);
      setTimeout(() => router.push("/login"), 2000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Reset failed");
    } finally {
      setBusy(false);
    }
  };

  if (!token) {
    return (
      <p className="rounded-lg border border-red-400/30 bg-red-400/10 px-3 py-2 text-xs text-red-300">
        Missing reset token — use the link from your email.
      </p>
    );
  }
  if (done) {
    return (
      <div className="flex items-center gap-3 rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-4 text-sm text-emerald-300">
        <Check className="h-4 w-4 shrink-0" /> Password updated — redirecting to sign in…
      </div>
    );
  }
  return (
    <div className="space-y-3">
      <label className="block space-y-1.5">
        <span className="flex items-center justify-between text-xs text-zinc-400">
          New password
          <span className={password.length >= 10 ? "text-emerald-400" : "text-zinc-500"}>
            {password.length >= 10 ? "✓ strong enough" : `${Math.max(0, 10 - password.length)} more characters needed`}
          </span>
        </span>
        <PasswordInput value={password} onChange={(e) => setPassword(e.target.value)}
               onKeyDown={(e) => e.key === "Enter" && submit()} placeholder="10+ characters" />
      </label>
      {error && (
        <p className="rounded-lg border border-red-400/30 bg-red-400/10 px-3 py-2 text-xs text-red-300">{error}</p>
      )}
      <GlowButton onClick={submit} disabled={busy || password.length < 10} className="w-full py-2.5">
        <KeyRound className="h-4 w-4" /> {busy ? "Updating…" : "Set new password"}
      </GlowButton>
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <AuthShell title="Set a new password" sub="Choose a strong password for your workspace.">
      <Suspense fallback={<p className="text-sm text-zinc-500">Loading…</p>}>
        <ResetForm />
      </Suspense>
    </AuthShell>
  );
}
