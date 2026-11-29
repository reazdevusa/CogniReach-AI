"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Rocket } from "lucide-react";
import { api } from "@/lib/api";
import { enterDemoMode, setToken } from "@/lib/auth";
import { AuthShell } from "@/components/auth-shell";
import { GlowButton, Input, PasswordInput } from "@/components/ui";

const PLANS = new Set(["starter", "pro", "enterprise"]);

function SignupForm() {
  const router = useRouter();
  const plan = useSearchParams().get("plan") ?? "";
  const [form, setForm] = useState({ company_name: "", full_name: "", email: "", password: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.register(form);
      localStorage.setItem("cr_last_email", form.email);
      setToken(res.access_token);
      // landing-page deep link: /signup?plan=pro → straight to Stripe checkout
      if (PLANS.has(plan)) {
        try {
          const r = await api.checkout(plan);
          if (r.checkout_url) { window.location.href = r.checkout_url; return; }
        } catch { /* fall through to dashboard */ }
      }
      router.push("/dashboard");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  };

  const valid = form.company_name && form.full_name && form.email && form.password.length >= 10;

  return (
    <AuthShell title="Create your workspace" sub="250 trial credits included — no card required.">
      <form className="space-y-3"
            onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <label className="block space-y-1.5">
          <span className="text-xs text-zinc-400">Company name</span>
          <Input name="organization" autoComplete="organization"
                 value={form.company_name} onChange={(e) => setForm({ ...form, company_name: e.target.value })} placeholder="Acme Corp" />
        </label>
        <label className="block space-y-1.5">
          <span className="text-xs text-zinc-400">Your name</span>
          <Input name="name" autoComplete="name"
                 value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} placeholder="Ada Lovelace" />
        </label>
        <label className="block space-y-1.5">
          <span className="text-xs text-zinc-400">Work email</span>
          <Input name="username" type="email" autoComplete="username"
                 value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="you@company.com" />
        </label>
        <label className="block space-y-1.5">
          <span className="flex items-center justify-between text-xs text-zinc-400">
            Password
            <span className={form.password.length >= 10 ? "text-emerald-400" : "text-zinc-500"}>
              {form.password.length >= 10 ? "✓ strong enough" : `${Math.max(0, 10 - form.password.length)} more characters needed`}
            </span>
          </span>
          <PasswordInput name="new-password" autoComplete="new-password"
                 value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} placeholder="10+ characters" />
        </label>
        {error && (
          <p className="rounded-lg border border-red-400/30 bg-red-400/10 px-3 py-2 text-xs text-red-300">{error}</p>
        )}
        <GlowButton type="submit" disabled={busy || !valid} className="w-full py-2.5">
          <Rocket className="h-4 w-4" /> {busy ? "Creating workspace…" : PLANS.has(plan) ? `Create workspace & subscribe (${plan})` : "Create workspace"}
        </GlowButton>
        <p className="pt-1 text-center text-xs text-zinc-500">
          Already have a workspace?{" "}
          <Link href="/login" className="text-accent-soft transition hover:text-white">Sign in</Link>
        </p>
        <button
          type="button"
          onClick={() => { enterDemoMode(); router.push("/dashboard"); }}
          className="w-full rounded-lg border border-hairline py-2 text-xs text-zinc-500 transition hover:border-accent/40 hover:text-zinc-300"
        >
          Explore in demo mode — no account needed
        </button>
        <p className="text-center font-mono text-[10px] text-zinc-600">
          By creating a workspace you agree to our{" "}
          <Link href="/terms" className="underline">Terms</Link> and{" "}
          <Link href="/privacy" className="underline">Privacy Policy</Link>.
        </p>
      </form>
    </AuthShell>
  );
}

export default function SignupPage() {
  return (
    <Suspense fallback={<AuthShell title="Create your workspace" sub="250 trial credits included — no card required."><div /></AuthShell>}>
      <SignupForm />
    </Suspense>
  );
}
