"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import { AuthShell } from "@/components/auth-shell";
import { GlowButton } from "@/components/ui";

function VerifyFlow() {
  const token = useSearchParams().get("token") ?? "";
  const [state, setState] = useState<"loading" | "ok" | "err">(token ? "loading" : "err");
  const [credits, setCredits] = useState(0);
  const [errMsg, setErrMsg] = useState("Missing verification token — use the link from your email.");

  useEffect(() => {
    if (!token) return;
    api.verifyEmail(token)
      .then((r) => { setCredits(r.trial_credits); setState("ok"); })
      .catch((e) => { setErrMsg(e instanceof Error ? e.message : "Verification failed"); setState("err"); });
  }, [token]);

  return (
    <div className="space-y-4 text-center">
      {state === "loading" && (
        <div className="flex items-center justify-center gap-2 text-sm text-zinc-400">
          <Loader2 className="h-4 w-4 animate-spin" /> Verifying your email…
        </div>
      )}
      {state === "ok" && (
        <>
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-400" />
          <p className="text-sm text-zinc-300">
            Email verified{credits > 0 ? ` — ${credits} trial credits added to your workspace` : ""}.
          </p>
          <Link href="/dashboard"><GlowButton className="w-full">Open your dashboard</GlowButton></Link>
        </>
      )}
      {state === "err" && (
        <>
          <XCircle className="mx-auto h-10 w-10 text-red-400" />
          <p className="rounded-lg border border-red-400/30 bg-red-400/10 px-3 py-2 text-xs text-red-300">
            {errMsg}
          </p>
          <Link href="/login" className="block text-xs text-zinc-400 underline underline-offset-4 hover:text-zinc-200">
            Back to sign in
          </Link>
        </>
      )}
    </div>
  );
}

export default function VerifyEmailPage() {
  return (
    <AuthShell title="Verify your email" sub="One click and your workspace is live.">
      <Suspense fallback={<div className="text-center text-sm text-zinc-500">Loading…</div>}>
        <VerifyFlow />
      </Suspense>
    </AuthShell>
  );
}
