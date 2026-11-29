"use client";
import Link from "next/link";
import { BrainCircuit } from "lucide-react";
import { GlassCard } from "@/components/ui";

export function AuthShell({ title, sub, children }: {
  title: string;
  sub: string;
  children: React.ReactNode;
}) {
  return (
    <main className="relative flex min-h-screen items-center justify-center overflow-hidden bg-void px-4">
      <div className="pointer-events-none fixed inset-0 bg-radial-fade" />
      <div className="pointer-events-none absolute left-1/2 top-1/3 h-[480px] w-[720px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent/10 blur-[140px]" />
      <div className="relative z-10 w-full max-w-md">
        <Link href="/" className="mb-8 flex items-center justify-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-accent to-accent-cyan shadow-glow-sm">
            <BrainCircuit className="h-4.5 w-4.5 text-white" />
          </div>
          <span className="text-lg font-semibold tracking-tight">
            CogniReach<span className="text-accent-soft"> AI</span>
          </span>
        </Link>
        <GlassCard glow className="p-7">
          <h1 className="text-xl font-semibold tracking-tight text-white">{title}</h1>
          <p className="mt-1 text-sm text-zinc-400">{sub}</p>
          <div className="mt-6">{children}</div>
        </GlassCard>
      </div>
    </main>
  );
}
