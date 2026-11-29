import { redirect } from "next/navigation";

/** Alias route — sidebar calls this page "Reply Inbox" but it lives at
 * /dashboard/inbox. Permanent redirect keeps either URL working. */
export default function ReplyInboxAlias() {
  redirect("/dashboard/inbox");
}
