"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { BookOpen, BrainCircuit, Gauge, Inbox, LayoutDashboard, LifeBuoy, Mail, Plug, Radar, Rocket, Settings, Sparkles, Store, Target, Users, Wand2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { useT } from "@/lib/i18n";

const NAV = [
  { href: "/dashboard", labelKey: "nav.command_center", icon: LayoutDashboard },
  { href: "/dashboard/campaigns", labelKey: "nav.campaigns", icon: Target },
  { href: "/dashboard/prospects", labelKey: "nav.prospects", icon: Radar },
  { href: "/dashboard/marketplace", labelKey: "nav.marketplace", icon: Store },
  { href: "/dashboard/growth-engine", labelKey: "nav.growth_engine", icon: Sparkles },
  { href: "/dashboard/prompt-orchestrator", labelKey: "nav.prompt_orchestrator", icon: Wand2 },
  { href: "/dashboard/universal-orchestrator", labelKey: "nav.universal", icon: Rocket },
  { href: "/dashboard/leads", labelKey: "nav.leads", icon: Users },
  { href: "/dashboard/approvals", labelKey: "nav.approvals", icon: Inbox },
  { href: "/dashboard/inbox", labelKey: "nav.inbox", icon: Mail },
  { href: "/dashboard/deliverability", labelKey: "nav.deliverability", icon: Gauge },
  { href: "/dashboard/integrations", labelKey: "nav.integrations", icon: Plug },
  { href: "/dashboard/settings", labelKey: "nav.settings", icon: Settings },
];

export function Sidebar() {
  const path = usePathname();
  const { t } = useT();
  return (
    <aside className="fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-hairline bg-obsidian/80 backdrop-blur-xl">
      <Link href="/dashboard" className="flex items-center gap-2 px-5 py-5">
        <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-accent to-accent-cyan shadow-glow-sm">
          <BrainCircuit className="h-4 w-4 text-white" />
        </div>
        <span className="font-semibold tracking-tight">CogniReach</span>
      </Link>
      <nav className="mt-2 flex-1 space-y-1 px-3">
        {NAV.map((n) => {
          const active = path === n.href;
          return (
            <Link
              key={n.href}
              href={n.href}
              className={cn(
                "group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition-all",
                active
                  ? "border border-accent/30 bg-accent/15 text-white shadow-glow-sm"
                  : "text-zinc-400 hover:bg-white/5 hover:text-zinc-100",
              )}
            >
              <n.icon className={cn("h-4 w-4", active ? "text-accent-soft" : "text-zinc-500 group-hover:text-zinc-300")} />
              {t(n.labelKey)}
            </Link>
          );
        })}
      </nav>
      <div className="space-y-1 border-t border-hairline px-3 py-3">
        <Link
          href="/docs"
          className="flex items-center gap-3 rounded-xl px-3 py-2 text-sm text-zinc-400 transition hover:bg-white/5 hover:text-zinc-100"
        >
          <BookOpen className="h-4 w-4 text-zinc-500" /> {t("nav.docs")}
        </Link>
        <a
          href="mailto:support@cognireach.ai"
          className="flex items-center gap-3 rounded-xl px-3 py-2 text-sm text-zinc-400 transition hover:bg-white/5 hover:text-zinc-100"
        >
          <LifeBuoy className="h-4 w-4 text-zinc-500" /> {t("nav.support")}
        </a>
        <div className="flex items-center gap-2 px-3 pt-2 font-mono text-[10px] uppercase tracking-wider text-zinc-500">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse-dot" />
          {t("nav.agents_ok")}
        </div>
      </div>
    </aside>
  );
}
