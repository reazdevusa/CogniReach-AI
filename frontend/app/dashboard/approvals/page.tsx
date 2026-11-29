"use client";
import { ApprovalDrawer } from "@/components/approval-drawer";
import { SectionTitle } from "@/components/ui";

export default function ApprovalsPage() {
  return (
    <div className="space-y-6">
      <SectionTitle
        eyebrow="Human-in-the-loop"
        title="Approval drawer"
        sub="Every AI-generated pitch waits here until a human approves — or switch to fully autonomous mode in Settings."
      />
      <ApprovalDrawer />
    </div>
  );
}
