// Issue #55: EmDash's scheduled tasks log D1 failures as console.error("[x] failed:", err).
// Workers Observability keeps only the stack frames of `err`, so the D1 message and its
// cause are lost. errorDetail() turns an Error into one line with name, message, code and
// the cause chain, then the stack. installErrorDetail() applies it to console.error args.
// It only adds text to log lines; it never changes control flow.

const MAX_CAUSE_DEPTH = 4;

function describe(err: Error): string {
  const parts = [`${err.name || "Error"}: ${err.message || "(empty message)"}`];
  const code = (err as { code?: unknown }).code;
  if (code !== undefined) parts.push(`code=${String(code)}`);
  return parts.join(" ");
}

export function errorDetail(err: Error): string {
  const chain = [describe(err)];
  let cause: unknown = (err as { cause?: unknown }).cause;
  const seen = new Set<unknown>([err]);
  for (let depth = 0; cause !== undefined && depth < MAX_CAUSE_DEPTH && !seen.has(cause); depth++) {
    seen.add(cause);
    if (cause instanceof Error) {
      chain.push(`cause: ${describe(cause)}`);
      cause = (cause as { cause?: unknown }).cause;
    } else {
      let text: string;
      try { text = typeof cause === "string" ? cause : JSON.stringify(cause); } catch { text = String(cause); }
      chain.push(`cause: ${text}`);
      break;
    }
  }
  const stack = typeof err.stack === "string" ? err.stack : "";
  return stack ? `${chain.join(" | ")}\n${stack}` : chain.join(" | ");
}

export function expandErrorArgs(args: unknown[]): unknown[] {
  return args.map((a) => (a instanceof Error ? errorDetail(a) : a));
}

const INSTALLED = Symbol.for("etop.errorDetail.installed");

/** Wrap console.error once per isolate. Safe to call more than once. */
export function installErrorDetail(target: Console = console): void {
  const c = target as Console & { [INSTALLED]?: boolean };
  if (c[INSTALLED]) return;
  const original = c.error.bind(c);
  c.error = (...args: unknown[]) => {
    let out: unknown[];
    try { out = expandErrorArgs(args); } catch { out = args; }
    original(...out);
  };
  c[INSTALLED] = true;
}
