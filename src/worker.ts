// Worker entry: Astro's handler, plus the Cron Trigger that runs EmDash's
// scheduled publishing and maintenance. PluginBridge is exported for the
// plugin sandbox (unused today; harmless when no plugin is installed).
import handler, { createScheduledHandler, PluginBridge } from "@emdash-cms/cloudflare/worker";
import { installErrorDetail } from "./lib/error-detail";
import { withSessionGuard } from "./lib/session-guard";

// Issue #55: log the D1 error message and cause, not only the stack frames.
installErrorDetail();

export { PluginBridge };

export default {
  ...handler,
  // Issue #68: decide what a failed session save means for this request (src/lib/session-guard.ts).
  fetch: (request, env, ctx) => withSessionGuard(request, () => handler.fetch!(request, env, ctx)),
  scheduled: createScheduledHandler(),
} satisfies ExportedHandler;
