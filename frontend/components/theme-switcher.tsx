"use client";
import { Contrast, Moon, Palette, Sun } from "lucide-react";
import { THEMES, useTheme, type ThemeName } from "@/lib/theme";
import { cn } from "@/lib/utils";

const META: Record<ThemeName, { label: string; icon: typeof Sun; title: string }> = {
  light: { label: "White", icon: Sun, title: "White background — high readability" },
  slate: { label: "Slate", icon: Contrast, title: "Slate — soft dim gray" },
  midnight: { label: "Night", icon: Moon, title: "Midnight — original dark theme" },
};

/** Visible theme menubar for the topbar — every text/bg color adapts. */
export function ThemeSwitcher() {
  const [theme, setTheme] = useTheme();
  return (
    <div className="flex items-center gap-0.5 rounded-full border border-hairline bg-white/[0.03] px-1 py-0.5"
         title="Choose a background theme">
      <Palette className="mx-1 h-3 w-3 text-zinc-500" />
      {THEMES.map((t) => {
        const M = META[t];
        const Icon = M.icon;
        const active = theme === t;
        return (
          <button key={t} title={M.title} onClick={() => setTheme(t)}
                  className={cn(
                    "flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider transition",
                    active ? "bg-accent/20 text-white" : "text-zinc-500 hover:text-zinc-300",
                  )}>
            <Icon className="h-3 w-3" />
            <span className="hidden xl:inline">{M.label}</span>
          </button>
        );
      })}
    </div>
  );
}
