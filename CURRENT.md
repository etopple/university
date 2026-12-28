# CURRENT — etopple/university (EmDash site, `starlight` branch)

Updated 2026-12-28 (issue #68, session saves).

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
- (2026-12-03 18:10Z update) `university-emdash-media` now holds `backups/emdash-backup-2026-12-03T18-10-18-acc792f0.json`
  and `...T18-11-00-a00f0f76.json` (1,715,109 bytes each); `university-emdash-media-preview` has no `backups/`.
  Earlier the same day: scheduled backup was never on. EmDash defaults `emdash:backups` to `enabled: false` and
  neither database has the setting. No `backups/` objects exist in either R2 bucket. On
  preview, "[backup] Scheduled backup failed" is the settings READ failing in the same
  transport errors, not a backup attempt.

## Changed in this branch (issue #68)
- Production `university-emdash` runs version a4970a17 (commit 0e1073d, deployed by hand 2026-12-05).
  Nothing was deployed on 2026-12-27.
- `src/lib/session-guard.ts`: the session store skips a save that changes nothing, and a failed save
  no longer turns a read into a 500. A failed save at sign-in, sign-out or on a write still answers 503.

## Open
- #57: `.github/workflows/deploy-preview.yml` deploys preview on every push to `starlight` (code only).
  It needs the GitHub secret `CLOUDFLARE_API_TOKEN` (environment `preview`), which is BJ's call. Once it runs,
  the #56 detail reaches preview and the next D1 failure shows its real message.
- Backups: two files appeared in production R2 at 18:10Z and 18:11Z on 2026-12-03. Confirm in Settings > Backups that the schedule is on (read only).
