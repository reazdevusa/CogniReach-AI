"use client";
/** shadcn-style primitives tuned for the CogniReach dark-luxury system. */
import { motion, type HTMLMotionProps } from "framer-motion";
import { Eye, EyeOff } from "lucide-react";
import { cn } from "@/lib/utils";
import { useState, type ReactNode } from "react";

export function GlassCard({ className, children, glow }: { className?: string; children: ReactNode; glow?: boolean }) {
  return (
    <div className={cn("glass glass-hover p-5", glow && "glow-border", className)}>{children}</div>
  );
}

export function MotionCard({ className, children, delay = 0, ...rest }: HTMLMotionProps<"div"> & { delay?: number }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.5, delay, ease: [0.21, 0.6, 0.35, 1] }}
      className={cn("glass glass-hover p-5", className)}
      {...rest}
    >
      {children}
    </motion.div>
  );
}

type BadgeTone = "violet" | "cyan" | "green" | "amber" | "red" | "zinc";

const tones: Record<BadgeTone, string> = {
  violet: "bg-accent/15 text-accent-soft border-accent/30",
  cyan: "bg-cyan-400/10 text-cyan-300 border-cyan-400/30",
  green: "bg-emerald-400/10 text-emerald-300 border-emerald-400/30",
  amber: "bg-amber-400/10 text-amber-300 border-amber-400/30",
  red: "bg-red-400/10 text-red-300 border-red-400/30",
  zinc: "bg-white/5 text-zinc-300 border-white/15",
};

export function Badge({ tone = "zinc", children, className }: { tone?: BadgeTone; children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider", tones[tone], className)}>
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const map: Record<string, BadgeTone> = {
    new: "zinc", scraping: "cyan", enriched: "cyan", analyzed: "violet",
    pitch_ready: "violet", awaiting_approval: "amber", queued: "amber",
    contacted: "cyan", replied: "green", paused: "red", unsubscribed: "red",
    bounced: "red", converted: "green",
    meeting_booked: "cyan", meeting_attended: "green", deal_closed: "violet",
    no_show: "red",
    draft: "zinc", active: "green", completed: "violet", archived: "zinc",
  };
  return <Badge tone={map[status] ?? "zinc"}>{status.replace(/_/g, " ")}</Badge>;
}

export function GlowButton({
  children, onClick, variant = "primary", className, disabled, type = "button",
  title,
}: {
  children: ReactNode; onClick?: () => void; variant?: "primary" | "ghost" | "danger";
  className?: string; disabled?: boolean; type?: "button" | "submit";
  title?: string;
}) {
  const styles = {
    primary:
      "bg-gradient-to-r from-accent to-indigo-500 text-white shadow-glow-sm hover:shadow-glow hover:brightness-110",
    ghost: "border border-hairline bg-white/5 text-zinc-200 hover:bg-white/10",
    danger: "border border-red-400/30 bg-red-400/10 text-red-300 hover:bg-red-400/20",
  }[variant];
  return (
    <motion.button
      whileTap={{ scale: 0.97 }}
      type={type}
      onClick={onClick}
      disabled={disabled}
      title={title}
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-medium transition-all disabled:cursor-not-allowed disabled:opacity-60",
        styles, className,
      )}
    >
      {children}
    </motion.button>
  );
}

export function Input({ className, ...props }: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "w-full rounded-xl border border-hairline bg-white/[0.04] px-3 py-2 text-sm text-zinc-100 placeholder-zinc-500 outline-none transition-colors focus:border-accent/60 focus:ring-1 focus:ring-accent/30",
        className,
      )}
      {...props}
    />
  );
}

export function PasswordInput({ className, ...props }: React.InputHTMLAttributes<HTMLInputElement>) {
  const [show, setShow] = useState(false);
  return (
    <div className="relative">
      <Input type={show ? "text" : "password"} className={cn("pr-10", className)} {...props} />
      <button
        type="button"
        tabIndex={-1}
        onClick={() => setShow((v) => !v)}
        aria-label={show ? "Hide password" : "Show password"}
        className="absolute right-3 top-1/2 -translate-y-1/2 text-zinc-500 transition hover:text-zinc-200"
      >
        {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </button>
    </div>
  );
}

export function Textarea({ className, ...props }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      className={cn(
        "w-full rounded-xl border border-hairline bg-white/[0.04] px-3 py-2 text-sm text-zinc-100 placeholder-zinc-500 outline-none transition-colors focus:border-accent/60 focus:ring-1 focus:ring-accent/30",
        className,
      )}
      {...props}
    />
  );
}

export function Select({ className, children, ...props }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "w-full rounded-xl border border-hairline bg-white/[0.04] px-3 py-2 text-sm text-zinc-100 outline-none focus:border-accent/60 [&>option]:bg-obsidian",
        className,
      )}
      {...props}
    >
      {children}
    </select>
  );
}

export function SectionTitle({ eyebrow, title, sub }: { eyebrow?: string; title: string; sub?: string }) {
  return (
    <div>
      {eyebrow && <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-accent-soft">{eyebrow}</p>}
      <h2 className="mt-1 text-xl font-semibold tracking-tight text-white">{title}</h2>
      {sub && <p className="mt-1 text-sm text-zinc-400">{sub}</p>}
    </div>
  );
}
