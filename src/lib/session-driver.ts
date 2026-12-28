// Astro session driver: Cloudflare KV (binding SESSION), wrapped by guardDriver (issue #68).
// Configured in astro.config.mjs under `session.driver`.
import cloudflareKVBinding from "unstorage/drivers/cloudflare-kv-binding";
import { guardDriver } from "./session-guard";

export default (opts: { binding: string }) => guardDriver(cloudflareKVBinding(opts));
