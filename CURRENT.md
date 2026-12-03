# CURRENT — etopple/university (EmDash site, `starlight` branch)

Updated 2026-12-03 (issue #55, scheduled tasks and D1).

## State
- Production Worker `university-emdash` runs version 0d528490 (commit b68bb2c, 2026-10-04).
  Preview Worker `university-emdash-preview` runs version 19c2d267 (commit 4ba7055).
  `starlight` HEAD is not deployed to production. No deploy pipeline exists: both Workers are
  deployed by hand with `scripts/infra/deploy.sh` (production asks for typed confirmation).
- Both Workers run EmDash cron every minute (`* * * * *`).

## Issue #55 findings (2026-12-03, read from Workers Observability and D1 analytics)
- Production cron is healthy: 0 scheduled-path errors in 7 days. The scheduler heartbeat
  (`system:scheduler:last_completed_at`) was current at 16:01Z.
- All the logged D1 failures are on the PREVIEW Worker: about 5% of its ticks (75 sampled
  error events in 24 h). Those ticks hang (p99 wall time 64 s, max 137 s) and then fail at
  `D1DatabaseSessionAlwaysPrimary._sendOrThrow`. D1 query analytics record no errors for
  either database, so the calls fail in transport, before D1 runs them. The log line
  carries no error message, only frames.
- Scheduled backup was never on. EmDash defaults `emdash:backups` to `enabled: false` and
  neither database has the setting. No `backups/` objects exist in either R2 bucket. On
  preview, "[backup] Scheduled backup failed" is the settings READ failing in the same
  transport errors, not a backup attempt.

## Changed in this branch
- `src/lib/error-detail.ts`: console.error now logs an Error's name, message, code and cause
  chain before the stack, so the next D1 failure shows its real message. Logging only.

## Open
- Deploy this change to preview (hand deploy: BJ's call) to capture the real D1 message.
- Turn on scheduled backups (Settings > Backups in the EmDash admin): BJ's call.
