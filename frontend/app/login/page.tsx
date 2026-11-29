"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { LogIn } from "lucide-react";
import { api } from "@/lib/api";
import { enterDemoMode, setToken } from "@/lib/auth";
import { AuthShell } from "@/components/auth-shell";
import { GlowButton, Input, PasswordInput } from "@/components/ui";

export default function LoginPage() {
  const router = useRouter();
  const [form, setForm] = useState({ email: "", password: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Returning users get their email prefilled — the password itself is
  // filled by the browser's password manager (never stored by us).
  useEffect(() => {
    const last = localStorage.getItem("cr_last_email");
    if (last) setForm((f) => ({ ...f, email: last }));
  }, []);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.login(form);
      localStorage.setItem("cr_last_email", form.email);
      setToken(res.access_token);
      router.push("/dashboard");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Login failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Welcome back" sub="Sign in to your command center.">
      <form className="space-y-3"
            onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <label className="block space-y-1.5">
          <span className="text-xs text-zinc-400">Work email</span>
          <Input id="username" name="username" type="email" autoComplete="username"
                 value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })}
                 placeholder="you@company.com" />
        </label>
        <label className="block space-y-1.5">
          <span className="text-xs text-zinc-400">Password</span>
          <PasswordInput id="current-password" name="password" autoComplete="current-password"
                 value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })}
                 placeholder="••••••••••" />
        </label>
        {error && (
          <p className="rounded-lg border border-red-400/30 bg-red-400/10 px-3 py-2 text-xs text-red-300">{error}</p>
        )}
        <GlowButton type="submit" disabled={busy || !form.email || !form.password} className="w-full py-2.5">
          <LogIn className="h-4 w-4" /> {busy ? "Signing in…" : "Sign in"}
        </GlowButton>
        <div className="flex items-center justify-between pt-1 text-xs">
          <Link href="/forgot-password" className="text-zinc-400 transition hover:text-white">Forgot password?</Link>
          <Link href="/signup" className="text-accent-soft transition hover:text-white">Create workspace</Link>
        </div>
        <button
          type="button"
          onClick={() => { enterDemoMode(); router.push("/dashboard"); }}
          className="w-full rounded-lg border border-hairline py-2 text-xs text-zinc-500 transition hover:border-accent/40 hover:text-zinc-300"
        >
          Explore in demo mode — no account needed
        </button>
      </form>
    </AuthShell>
  );
}
