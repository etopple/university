#!/usr/bin/env bash
# Print the version id the PREVIEW Worker serves now (100% of traffic), or nothing on any error.
# Used by .github/workflows/deploy-preview.yml to roll back only a deploy this run made (#57).
set -uo pipefail
cd "$(dirname "$0")/../.."
npx wrangler deployments list --json --config wrangler.jsonc --env preview 2>/dev/null | node -e "
  let s = ''; process.stdin.on('data', d => s += d).on('end', () => {
    try {
      const d = JSON.parse(s), v = d[d.length - 1].versions;
      if (v.length === 1 && v[0].percentage === 100) process.stdout.write(v[0].version_id);
    } catch {}
  });"
