"use client";
import { BrainCircuit } from "lucide-react";
import { useAuthGuard } from "@/lib/auth";

/** Wraps /dashboard — redirects to /login when a live API rejects the
 * session; renders on demo data when no backend is reachable. */
export function AuthGate({ children }: { children: React.ReactNode }) {
  const state = useAuthGuard();
  if (state === "checking") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-void">
        <BrainCircuit className="h-8 w-8 animate-pulse text-accent-soft" />
      </div>
    );
  }
  return <>{children}</>;
}
