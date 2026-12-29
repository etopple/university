import { fileURLToPath } from "node:url";
import { defineConfig } from "astro/config";
import starlight from "@astrojs/starlight";
import cloudflare from "@astrojs/cloudflare";
import react from "@astrojs/react";
import sitemap from "@astrojs/sitemap";
import emdash from "emdash/astro";
import { d1, r2, access } from "@emdash-cms/cloudflare";
import { universityBoxes } from "./src/plugins/university-boxes.mjs";

// Editor sign-in: Cloudflare Access (eTop's Entra SSO). The Access app covers
// /_emdash/* only, so the public site stays public. The first person to open
// the admin becomes Admin; everyone else Access lets in is an Editor (40),
// which can edit and publish any page. `astro dev` falls back to passkeys.
const auth = access({
  teamDomain: "etoptech.cloudflareaccess.com",
  audienceEnvVar: "CF_ACCESS_AUDIENCE",
  autoProvision: true,
  defaultRole: 40,
});

export default defineConfig({
  site: "https://university.etop.tech",
  trailingSlash: "ignore",
  output: "server",
  // Starlight 0.43 stopped forcing this, and Astro's default ("attribute") gives scoped styles
  // a higher specificity. "where" keeps the CSS rules as they were under Starlight 0.42, so
  // src/styles/custom.css still overrides Starlight's components the same way.
  scopedStyleStrategy: "where",
  adapter: cloudflare(),
  // Astro sessions in KV (binding SESSION), through a guard that skips unchanged saves and
  // keeps a failed save from breaking a read (issue #68). See src/lib/session-guard.ts.
  session: {
    driver: {
      entrypoint: fileURLToPath(new URL("./src/lib/session-driver.ts", import.meta.url)),
      config: { binding: "SESSION" },
    },
  },
  vite: {
    // Starlight/Astro's markdown engine is a native module that cannot load in
    // a Worker. Nothing compiles markdown at request time, so the Worker
    // bundle gets a stub (src/stubs/satteri.mjs), in `astro dev` too (it also
    // runs pages in workerd).
    resolve: {
      alias: { satteri: fileURLToPath(new URL("./src/stubs/satteri.mjs", import.meta.url)) },
    },
  },
  markdown: {
    shikiConfig: {
      theme: "github-dark-default",
    },
  },
  integrations: [
    // The sitemaps are server-rendered from EmDash (src/pages/sitemap-*.xml.ts, issue #35).
    // Starlight adds a build-time sitemap unless one is listed here. From EmDash 1.7 it finds
    // the fixed admin path /_emdash/visual-editing/comments and writes static
    // sitemap-index.xml and sitemap-0.xml, which are served before the Worker and hide the
    // real sitemap. The filter lists no URL, so no file is written. deploy.sh refuses one.
    sitemap({ filter: () => false }),
    react(), // EmDash's admin is a React app
    emdash({
      database: d1({ binding: "DB" }),
      storage: r2({ binding: "MEDIA" }),
      auth,
      // Note boxes and collapsible sections as editable blocks (issue #15).
      plugins: [universityBoxes()],
    }),
    starlight({
      title: "eTop University",
      description:
        "Tutorials, guides, and policies from eTop Technology — your MSP learning hub.",
      logo: {
        src: "./src/assets/etop-help-logo.png",
        replacesTitle: false,
      },
      favicon: "/favicon.png",
      // LinkedIn only: the GitHub link meant nothing to clients (issue #48).
      social: [{ icon: "linkedin", label: "LinkedIn", href: "https://www.linkedin.com/company/etop-technology" }],
      // Pages are server-rendered from EmDash by src/pages/[...slug].astro,
      // which also passes the sidebar (EmDash menu "docs-sidebar").
      sidebar: [],
      disable404Route: true,
      pagefind: false,
      lastUpdated: true,
      pagination: true,
      customCss: ["@fontsource-variable/inter", "./src/styles/custom.css"],
      components: {
        Search: "./src/components/Search.astro",
      },
      head: [
        // Starlight also adds this link because a sitemap integration is listed; it drops the copy.
        { tag: "link", attrs: { rel: "sitemap", href: "/sitemap-index.xml" } },
        {
          tag: "meta",
          attrs: { name: "robots", content: "index,follow" },
        },
      ],
    }),
  ],
});
