"use client";
import Link from "next/link";
import { motion } from "framer-motion";
import {
  ArrowRight, BrainCircuit, Check, CircuitBoard, Database, Fingerprint,
  Radar, ShieldCheck, Sparkles, Workflow, Zap,
} from "lucide-react";
import { AgentTerminal } from "@/components/agent-terminal";
import { RoiCalculator } from "@/components/roi-calculator";
import { GlowButton } from "@/components/ui";

const AGENTS = [
  {
    icon: Radar, tag: "AGENT 01", name: "Scraper & Profiler",
    desc: "Ingests LinkedIn profiles, work history, skills, recent posts, company domains and tech footprints — structured into vector embeddings.",
  },
  {
    icon: BrainCircuit, tag: "AGENT 02", name: "Gap Identifier",
    desc: "Detects missing AI workflows and operational inefficiencies. Every finding must cite verbatim source evidence — zero hallucination.",
  },
  {
    icon: Sparkles, tag: "AGENT 03", name: "Pitch Synthesis",
    desc: "Composes 1-to-1 outreach: contextual icebreaker, quantified gap observation, soft CTA. Regenerates if evidence can't be grounded.",
  },
  {
    icon: CircuitBoard, tag: "AGENT 04", name: "Sentinel & Circuit Breaker",
    desc: "Classifies replies in real time and pauses sequences within 3 seconds. Positive replies fire instant Slack/CRM alerts.",
  },
];

const FEATURES = [
  { icon: Fingerprint, title: "Deep Intelligence Ingestion", desc: "LinkedIn profiles, company tech-stack fingerprinting, and live news signals fused into per-lead intelligence dossiers." },
  { icon: Database, title: "Vector-Native Memory", desc: "Every scraped artifact embedded into a per-tenant Qdrant collection for retrieval-grounded reasoning." },
  { icon: ShieldCheck, title: "Enterprise Safety Rails", desc: "Daily account caps, 180–480s humanized dispatch jitter, HITL approval drawer, and automatic circuit breaking." },
  { icon: Workflow, title: "Multi-Channel Fallback", desc: "Unfulfilled LinkedIn connections cascade into cold-email sequences automatically." },
  { icon: Zap, title: "Real-Time Webhooks", desc: "Positive replies trigger Slack, HubSpot, Zapier or Calendly the moment sentiment is classified." },
  { icon: Database, title: "Tenant-Isolated Vault", desc: "AES-256-GCM per-tenant key derivation for LinkedIn sessions, SMTP credentials and API keys." },
];

const TIERS = [
  { name: "Starter", price: 199, credits: "500 enrichment credits", features: ["1 campaign", "500 leads / mo", "LinkedIn + email", "HITL approval mode", "Slack alerts"], hot: false },
  { name: "Pro", price: 499, credits: "2,000 enrichment credits", features: ["5 campaigns", "2,000 leads / mo", "Multi-channel fallback", "Autonomous + HITL modes", "CRM webhooks", "Priority queue"], hot: true },
  { name: "Enterprise", price: 999, credits: "6,000 enrichment credits", features: ["Unlimited campaigns", "Unlimited lead seats", "Multi-account LinkedIn seats", "Custom sequences", "Audit log + custom onboarding", "SLA-backed support · DPA"], hot: false },
];

export default function LandingPage() {
  return (
    <main className="relative overflow-hidden">
      {/* ambient background */}
      <div className="pointer-events-none absolute inset-0 bg-radial-fade" />
      <div className="pointer-events-none absolute inset-0 bg-grid-fade bg-grid [mask-image:radial-gradient(ellipse_70%_60%_at_50%_0%,black,transparent)]" />

      {/* nav — fixed so it never leaves the viewport */}
      <nav className="fixed inset-x-0 top-0 z-[60] border-b border-hairline/50 bg-void/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-accent to-accent-cyan shadow-glow-sm">
              <BrainCircuit className="h-4.5 w-4.5 text-white" />
            </div>
            <span className="text-lg font-semibold tracking-tight">CogniReach<span className="text-accent-soft"> AI</span></span>
          </div>
          <div className="hidden items-center gap-8 text-sm text-zinc-400 md:flex">
            <a href="#agents" className="transition hover:text-white">Agents</a>
            <a href="#features" className="transition hover:text-white">Platform</a>
            <a href="#roi" className="transition hover:text-white">ROI</a>
            <a href="#pricing" className="transition hover:text-white">Pricing</a>
          </div>
          <div className="flex items-center gap-3">
            <Link href="/login" className="text-sm text-zinc-400 transition hover:text-white">Sign in</Link>
            <Link href="/signup">
              <GlowButton>Start free <ArrowRight className="h-4 w-4" /></GlowButton>
            </Link>
          </div>
        </div>
      </nav>

      {/* hero */}
      <section className="relative z-10 mx-auto max-w-6xl px-6 pb-20 pt-32 text-center">
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6 }}>
          <div className="mx-auto mb-6 inline-flex items-center gap-2 rounded-full border border-accent/30 bg-accent/10 px-4 py-1.5 text-xs text-accent-soft">
            <span className="h-1.5 w-1.5 rounded-full bg-accent-cyan animate-pulse-dot" />
            4-agent autonomous pipeline · now in private beta
          </div>
          <h1 className="mx-auto max-w-4xl text-5xl font-bold leading-[1.05] tracking-tight md:text-7xl">
            Outreach that <span className="text-gradient">reasons</span> before it speaks.
          </h1>
          <p className="mx-auto mt-6 max-w-2xl text-lg text-zinc-400">
            CogniReach deploys four cooperating AI agents that scrape your prospects, identify
            verified business gaps, and write 1-to-1 outreach grounded in real evidence —
            then pause themselves the instant a human replies.
          </p>
          <div className="mt-10 flex items-center justify-center gap-4">
            <Link href="/signup">
              <GlowButton className="px-7 py-3 text-base">Start free — 250 credits <ArrowRight className="h-4 w-4" /></GlowButton>
            </Link>
            <a href="#pricing">
              <GlowButton variant="ghost" className="px-7 py-3 text-base">View pricing</GlowButton>
            </a>
          </div>
          <div className="mt-6 flex items-center justify-center gap-6 font-mono text-[11px] uppercase tracking-wider text-zinc-500">
            <span>0% hallucination guarantee</span><span>·</span>
            <span>3s reply circuit-breaker</span><span>·</span>
            <span>SOC2-aligned vault</span>
          </div>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, y: 40 }} animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.8, delay: 0.3 }}
          className="mx-auto mt-16 max-w-3xl"
        >
          <AgentTerminal />
        </motion.div>
      </section>

      {/* agents */}
      <section id="agents" className="relative z-10 mx-auto max-w-6xl scroll-mt-24 px-6 py-20">
        <p className="text-center font-mono text-[11px] uppercase tracking-[0.25em] text-accent-soft">The cognitive core</p>
        <h2 className="mt-3 text-center text-3xl font-semibold tracking-tight md:text-4xl">Four agents. One pipeline.</h2>
        <div className="mt-12 grid gap-5 md:grid-cols-2 lg:grid-cols-4">
          {AGENTS.map((a, i) => (
            <motion.div
              key={a.tag}
              initial={{ opacity: 0, y: 24 }} whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }} transition={{ delay: i * 0.08, duration: 0.5 }}
              className="glass glass-hover group relative overflow-hidden p-6"
            >
              <div className="absolute -right-6 -top-6 h-24 w-24 rounded-full bg-accent/10 blur-2xl transition-all group-hover:bg-accent/25" />
              <a.icon className="h-6 w-6 text-accent-soft" />
              <p className="mt-4 font-mono text-[10px] tracking-[0.2em] text-zinc-500">{a.tag}</p>
              <h3 className="mt-1 font-semibold text-white">{a.name}</h3>
              <p className="mt-2 text-sm leading-relaxed text-zinc-400">{a.desc}</p>
            </motion.div>
          ))}
        </div>
      </section>

      {/* feature matrix */}
      <section id="features" className="relative z-10 mx-auto max-w-6xl scroll-mt-24 px-6 py-20">
        <h2 className="text-center text-3xl font-semibold tracking-tight md:text-4xl">Built like infrastructure,<br />not a plugin.</h2>
        <div className="mt-12 grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f, i) => (
            <motion.div
              key={f.title}
              initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }} transition={{ delay: i * 0.06 }}
              className="glass glass-hover p-6"
            >
              <f.icon className="h-5 w-5 text-accent-cyan" />
              <h3 className="mt-3 font-medium text-white">{f.title}</h3>
              <p className="mt-1.5 text-sm text-zinc-400">{f.desc}</p>
            </motion.div>
          ))}
        </div>
      </section>

      {/* ROI */}
      <section id="roi" className="relative z-10 mx-auto max-w-5xl scroll-mt-24 px-6 py-20">
        <h2 className="mb-10 text-center text-3xl font-semibold tracking-tight md:text-4xl">Model your pipeline.</h2>
        <RoiCalculator />
      </section>

      {/* pricing */}
      <section id="pricing" className="relative z-10 mx-auto max-w-6xl scroll-mt-24 px-6 py-20">
        <h2 className="text-center text-3xl font-semibold tracking-tight md:text-4xl">Pricing that scales with pipeline.</h2>
        <div className="mt-12 grid gap-6 md:grid-cols-3">
          {TIERS.map((t, i) => (
            <motion.div
              key={t.name}
              initial={{ opacity: 0, y: 24 }} whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }} transition={{ delay: i * 0.08 }}
              className={`glass relative flex flex-col p-7 ${t.hot ? "glow-border shadow-glow" : ""}`}
            >
              {t.hot && (
                <span className="absolute -top-3 left-1/2 -translate-x-1/2 rounded-full bg-gradient-to-r from-accent to-accent-cyan px-3 py-1 text-[11px] font-semibold text-white shadow-glow-sm">
                  MOST DEPLOYED
                </span>
              )}
              <h3 className="text-lg font-semibold">{t.name}</h3>
              <div className="mt-3 flex items-baseline gap-1">
                <span className="text-4xl font-bold tracking-tight">${t.price}</span>
                <span className="text-sm text-zinc-500">/mo</span>
              </div>
              <p className="mt-1 font-mono text-xs text-cyan-300">{t.credits}</p>
              <ul className="mt-6 flex-1 space-y-2.5 text-sm text-zinc-300">
                {t.features.map((f) => (
                  <li key={f} className="flex items-start gap-2">
                    <Check className="mt-0.5 h-4 w-4 shrink-0 text-accent-soft" /> {f}
                  </li>
                ))}
              </ul>
              <Link href={`/signup?plan=${t.name.toLowerCase()}`} className="mt-8">
                <GlowButton variant={t.hot ? "primary" : "ghost"} className="w-full">
                  Deploy {t.name}
                </GlowButton>
              </Link>
            </motion.div>
          ))}
        </div>
      </section>

      {/* footer CTA */}
      <section className="relative z-10 border-t border-hairline py-20 text-center">
        <h2 className="text-3xl font-semibold tracking-tight">Your next 100 replies are already waiting.</h2>
        <p className="mt-3 text-zinc-400">Deploy the pipeline in under five minutes.</p>
        <Link href="/signup" className="mt-8 inline-block">
          <GlowButton className="px-8 py-3 text-base">Enter Command Center <ArrowRight className="h-4 w-4" /></GlowButton>
        </Link>
        <div className="mt-16 flex items-center justify-center gap-6 font-mono text-[11px] uppercase tracking-widest text-zinc-600">
          <span>CogniReach AI © 2026 — Autonomous outreach infrastructure</span>
          <Link href="/docs" className="transition hover:text-zinc-400">Docs</Link>
          <Link href="/privacy" className="transition hover:text-zinc-400">Privacy</Link>
          <Link href="/terms" className="transition hover:text-zinc-400">Terms</Link>
        </div>
      </section>
    </main>
  );
}
