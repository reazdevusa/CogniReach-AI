"use client";
/** Live agent reasoning terminal — SSE-fed with graceful demo fallback. */
import { useEffect, useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Terminal } from "lucide-react";
import type { AgentLog } from "@/lib/types";
import { api, streamAgentLogs } from "@/lib/api";
import { mock } from "@/lib/mock";
import { cn, fmtTime } from "@/lib/utils";

const AGENT_LABEL: Record<string, string> = {
  agent_1_profiler: "A1·PROFILER",
  agent_2_gap_identifier: "A2·GAP-SCAN",
  agent_3_pitch_synthesis: "A3·SYNTH",
  agent_4_sentiment: "A4·SENTINEL",
};

const LEVEL_COLOR: Record<string, string> = {
  info: "text-zinc-300",
  success: "text-emerald-300",
  warn: "text-amber-300",
  error: "text-red-300",
};

export function AgentTerminal({ className }: { className?: string }) {
  const [logs, setLogs] = useState<AgentLog[]>([]);
  const [live, setLive] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const demoIdx = useRef(0);

  useEffect(() => {
    api.agentLogs().then((initial) => setLogs(initial.slice().reverse()));

    let stop: (() => void) | undefined;
    try {
      stop = streamAgentLogs((log) => {
        setLive(true);
        setLogs((l) => [...l.slice(-199), log]);
      });
    } catch {
      /* SSE unavailable */
    }

    // demo tick — emits synthetic reasoning lines when backend is offline
    const timer = setInterval(() => {
      if (live) return;
      const next = mock.agentLogs[demoIdx.current % mock.agentLogs.length];
      demoIdx.current += 1;
      setLogs((l) => [...l.slice(-199), { ...next, id: `${next.id}-${Date.now()}`, created_at: new Date().toISOString() }]);
    }, 2800);

    return () => {
      stop?.();
      clearInterval(timer);
    };
  }, [live]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [logs]);

  return (
    <div className={cn("glass flex flex-col overflow-hidden", className)}>
      <div className="flex items-center justify-between border-b border-hairline px-4 py-2.5">
        <div className="flex items-center gap-2 text-xs text-zinc-400">
          <Terminal className="h-3.5 w-3.5 text-accent-soft" />
          <span className="font-mono uppercase tracking-wider">Cognitive Reasoning Core</span>
        </div>
        <div className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-wider">
          <span className={cn("h-1.5 w-1.5 rounded-full", live ? "bg-emerald-400 animate-pulse-dot" : "bg-amber-400 animate-pulse-dot")} />
          <span className="text-zinc-500">{live ? "live" : "simulated"}</span>
        </div>
      </div>
      <div ref={scrollRef} className="terminal-scroll h-72 overflow-y-auto p-4 font-mono text-[12px] leading-relaxed">
        <AnimatePresence initial={false}>
          {logs.map((log) => (
            <motion.div
              key={log.id}
              initial={{ opacity: 0, x: -8 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.25 }}
              className="flex gap-3 py-0.5"
            >
              <span className="shrink-0 text-zinc-600">{fmtTime(log.created_at)}</span>
              <span className="w-24 shrink-0 text-accent-soft">{AGENT_LABEL[log.agent] ?? log.agent}</span>
              <span className={cn("min-w-0", LEVEL_COLOR[log.level] ?? "text-zinc-300")}>{log.message}</span>
            </motion.div>
          ))}
        </AnimatePresence>
        <div className="mt-1 flex items-center gap-1 text-accent-soft">
          <span className="animate-pulse-dot">▊</span>
        </div>
      </div>
    </div>
  );
}
