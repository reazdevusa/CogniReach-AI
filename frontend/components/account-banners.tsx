"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, MailWarning, X } from "lucide-react";
import { api } from "@/lib/api";
import type { MeResponse } from "@/lib/types";

/** Slim account-state banners pinned under the topbar:
 * unverified email → claim trial credits; zero credits → upgrade CTA. */
export function AccountBanners() {
  const [me, setMe] = useState<MeResponse | null>(null);
  const [dismissed, setDismissed] = useState(false);
  const [resent, setResent] = useState(false);

  useEffect(() => {
    api.me().then(setMe).catch(() => setMe(null));
  }, []);

  if (!me || dismissed) return null;

  if (!me.email_verified) {
    return (
      <div className="flex items-center gap-3 border-b border-amber-500/20 bg-amber-500/10 px-8 py-2 text-[13px] text-amber-200">
        <MailWarning className="h-4 w-4 shrink-0" />
        <span className="flex-1">
          Verify <strong>{me.email}</strong> to claim your 250 trial credits.
          {resent ? " Link sent — check your inbox." : ""}
        </span>
        {!resent && (
          <button
            onClick={async () => { await api.resendVerification().catch(() => {}); setResent(true); }}
            className="rounded-md border border-amber-400/40 px-2.5 py-1 text-xs font-medium hover:bg-amber-400/10"
          >
            Resend link
          </button>
        )}
        <button onClick={() => setDismissed(true)} aria-label="Dismiss" className="text-amber-300/70 hover:text-amber-200">
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    );
  }

  if (me.email_verified && me.credit_balance <= 0) {
    return (
      <div className="flex items-center gap-3 border-b border-violet-500/20 bg-violet-500/10 px-8 py-2 text-[13px] text-violet-200">
        <AlertTriangle className="h-4 w-4 shrink-0" />
        <span className="flex-1">
          Trial credits exhausted — enrichment and pitch generation are paused.
        </span>
        <Link
          href="/dashboard/integrations"
          className="rounded-md border border-violet-400/40 px-2.5 py-1 text-xs font-medium hover:bg-violet-400/10"
        >
          Upgrade plan
        </Link>
        <button onClick={() => setDismissed(true)} aria-label="Dismiss" className="text-violet-300/70 hover:text-violet-200">
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    );
  }

  return null;
}
