# Tadimetre public rendering and SEO

## Production performance baseline and optimization

The [performance report](performance-verification.md) records both sets of 27 December 2026 PageSpeed results, the Lighthouse findings, local measurements and the release checklist. It distinguishes the free static release from the optional server. The deployed frontend revision reported by Render was d5f5752, and the optimization worktree uses d582d48.

## Scope and evidence

Render reported production frontend commit `d5f5752`. The implementation started from `main` at `d582d4829986a293ddc13cbfe383dad9ef874be7`. The production HTTP audit and local replay used the same seven venue IDs and nine public WebP files. The replay loaded the public catalogue into a disposable PostgreSQL database, assigned synthetic reviewer labels and served the images from temporary local storage. FastAPI, Uvicorn and the built Node.js frontend ran on loopback. The process used unauthenticated HTTP requests and inspected bodies, headers, XML and JSON.

| Measurement | Production baseline | Local Node.js SSR |
| --- | ---: | ---: |
| Venue links in initial homepage HTML | 0 | 7 |
| Venue pages with an H1, review, canonical and JSON-LD | 0 of 7 | 7 of 7 |
| Distinct venue titles and descriptions | 1 each | 7 each |
| Sitemap URLs | HTML fallback | 8 XML entries |
| Robots file | HTTP 404 | HTTP 200, plain text |
| Missing venue and unknown path | HTTP 200 | HTTP 404 |
| Homepage HTML, uncompressed | 739 bytes | 27,627 bytes |
| Homepage HTML, Brotli | 371 bytes | 4,871 bytes |
| Main JS and CSS, Brotli | 100,201 bytes | 85,584 bytes |
| Seven original covers versus 480 px variants | 1,488,430 bytes | 431,948 bytes |
| First original cover versus 480 px variant | 519,388 bytes | 80,192 bytes |
| Seven original covers versus 800 px variants | 1,488,430 bytes | 1,113,340 bytes |

The 480 px covers were 71.0% smaller and the first cover was 84.6% smaller. At 800 px the total reduction was 25.2%. These figures compare files requested at fixed widths. The browser chooses the actual resource based on layout and pixel density. The original files remain available for the lightbox. The SSR document carries additional HTML and initial JSON, which explains the increase in document bytes. The compressed size varies slightly with asset filenames. Compression settings differ between the production host and the local server.

For a seven-card listing, the former client path needed two catalogue requests and up to seven review requests as cards entered the viewport. The static client now requests one catalogue response containing the filter options and reviewer selections. A combined venue endpoint supplies the selected review and all published sibling evaluations in one response. The optional SSR server makes that request before sending HTML. This is a request-count comparison from the code paths and an HTTP integration test. It excludes photos, analytics and other assets.

The table above measures the optional request-time SSR server. The [static release verification](static-release-verification.md) records the selected Render Static Site build and the separate HTTP replay of its proposed rewrite rules. It contains zero stored venue reviews. The client retrieves current publication data after hydration.

The measurements establish HTML coverage and payload size. Field performance, browser hydration, visual parity, Google-selected canonicals, indexing, rich-result eligibility and search traffic require separate validation.

## Engineering decisions

- **Public rendering** uses React 19, TypeScript, Vite and the Node.js HTTP server. Both builds share the routing and page components. Public requests use `renderToString`, escaped JSON and `hydrateRoot`. Browser-only effects start after hydration. The server uses the public API without forwarding user cookies into document data requests.
- **Routing** preserves `/mekanlar/{place_id}` for every evaluation. The server redirects trailing slashes, sends HTTP 404 for invalid or missing documents and returns 503 for unavailable upstream data. Admin documents use client rendering and an indexing exclusion header. The proxy streams API traffic, preserving request bodies and multiple response cookies.
- **Discovery** uses the shared publication predicate in SQLAlchemy. FastAPI generates the sitemap from every public evaluation, including legacy records. The catalogue groups physical venues, retaining separate evaluation links. Search and filter results use `noindex,follow`. Valid unfiltered pagination is self-canonical. Query parameters remain available for back navigation.
- **Metadata** uses Turkish titles and review excerpts. JSON-LD describes the website and the venue with its visible locality, region, images and attributable individual review. A single evaluation score uses the 1–5 scale. Street address is omitted from the markup because the public design only displays district and city. Full local business rich-result eligibility needs independent validation.
- **Photo delivery** uses Pillow and WebP for 320, 480, 640, 720, 800 and 1200 px variants. Managed images use `srcset`, responsive sizes and first-image priority. A versioned ETag is checked after public visibility. The API checks publication before revalidation and caches up to 12 generated variants at widths up to 800 px per process. The remaining variants are generated on demand. Editors can add a caption during upload or change it later. The public gallery uses the caption as alt text and falls back to the venue name and photo number.
- **Caching** uses `no-store` on documents and the sitemap to reflect editorial changes immediately. Hashed assets use immutable caching. The Node server precompresses text assets with Brotli and gzip. The bundled fonts use WOFF2. Dynamic HTML and XML are compressed per response.
- **Analytics** retains the existing GA4 consent checks, manual page views, sanitized attribution and fixed route labels. The public title and canonical are independent of the analytics payload. Admin pages remain outside public measurement.

## Verification

Baseline checks included a successful TypeScript/Vite build, four GA4 tests and 636 backend passes with three Redis tests skipped. The implementation used failing regression tests, production-build HTTP tests and a local replay with disposable PostgreSQL 17, pgvector and Redis 7.4. The final runs passed 642 backend tests and 22 frontend tests, including the four original GA4 tests. The backend emitted one existing Starlette TestClient deprecation warning.

Run `npm ci` and `npm test` in `frontend/` with Node.js 24 or newer. For the backend, migrate a disposable database to Alembic head, set `RUN_POSTGRES_TESTS=1` and point `TEST_REDIS_URL` to a disposable Redis instance. Run `python -m pytest -q` in `backend/`. The suite exercises publication changes, multi-review grouping, Turkish filtering, image revalidation, caption persistence, status codes, URL variants, escaped structured data, asset delivery and proxy behavior.

## Search Console baseline

The owner verified the `tadimetre.com` Domain property by DNS on 27 December 2026. Google already indexed the HTTPS homepage and `/mekanlar/2`. Googlebot Smartphone successfully fetched the homepage on 23 December 2026 at 15:45:28. Crawling and indexing were allowed. Google chose the inspected homepage URL as canonical. The page supplied no canonical declaration.

Search Console showed a temporary sitemap processing error. The owner had yet to submit a sitemap, and the HTTP audit returned HTML at the sitemap URL. Performance and indexing reports were processing. Mobile and desktop field data were insufficient for Core Web Vitals. Detailed venue inspection and rendered HTML remain pending. These observations predate the implementation.

## Free hosting decision

Keep `tadimetre-frontend` on Render Static Sites for the first release. Google already indexed the two inspected URLs. The stable homepage, privacy page, 404 document and robots file can be served from the CDN even when the backend is asleep. The build requires no catalogue fetch or publication-triggered rebuild. This avoids storing reviews that could subsequently be withdrawn. [Render Static Sites](https://render.com/docs/static-sites)

A second free web service can sleep after 15 minutes without traffic and take about one minute to resume. Render allocates 750 free instance hours across the workspace each month. A second server would use hours alongside the backend and could delay the first document while both services wake. The SSR server's 10-second upstream timeout can return 503 when the backend is cold. These are documented constraints and a potential timeout, with no measured production cold-start duration. [Render free tier](https://render.com/docs/free)

The static build gives the homepage and privacy page initial markup. The admin fallback has a dedicated noindex document. Venue details, search results and pagination still require JavaScript for current data and route-specific metadata. The static fallback for `/mekanlar/*` returns HTTP 200 even when the API returns 404. React then renders the missing page and sets `noindex`. A static rewrite cannot inspect publication status. The full SSR server remains available for live venue HTML and true document-level status codes. A decision to activate it should follow measured crawler and performance results.

## Release checks

1. After approval, deploy the additive FastAPI endpoints first and verify the catalogue, photo variants and XML at `https://tadimetre-backend.onrender.com/api/v1/places/sitemap.xml`. Keep the current static site build command `npm ci && npm run build`, root `frontend`, publish directory `dist`, and existing public GA4 configuration. The server bundle is outside the publish directory.
2. After the new files are available, replace the current catch-all with these ordered **Rewrite** rules. Render serves matching files before applying rewrite rules. The domain root uses `index.html` automatically. [Render rewrite matching](https://render.com/docs/redirects-rewrites)

   | Source | Destination |
   | --- | --- |
   | `/api/*` | `https://tadimetre-backend.onrender.com/api/*` |
   | `/sitemap.xml` | `https://tadimetre-backend.onrender.com/api/v1/places/sitemap.xml` |
   | `/gizlilik` | `/gizlilik.html` |
   | `/gizlilik/` | `/gizlilik.html` |
   | `/admin` | `/admin.html` |
   | `/admin/*` | `/admin.html` |
   | `/mekanlar/*` | `/app.html` |

3. The dedicated admin HTML includes `noindex,nofollow`. Verify that it appears at the requested admin paths and that venue responses remain indexable. The [static release runbook](static-release-verification.md) includes manual checks and rollback steps. Check XML content type at the apex sitemap, robots, live publication and withdrawal, unknown paths, filter context, admin login, GA4 consent, gallery controls, mobile layout and client navigation. Confirm that the backend's cold start does not cause an HTML response at the sitemap URL. [Google’s JavaScript indexing guidance](https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics)
4. Submit `https://tadimetre.com/sitemap.xml` in the verified property after the live XML check. Inspect the homepage, a venue and a missing ID. Compare declared and selected canonicals, rendered content, soft 404s and field performance when reports mature. Target the 75th percentile of mobile LCP at or below 2.5 seconds, INP at or below 200 ms and CLS at or below 0.1.
5. If full SSR becomes necessary, evaluate the existing free usage before staging a Node.js web service. Use the same build command with `npm start` and `API_PROXY_TARGET=https://tadimetre-backend.onrender.com`. Verify cold and warm requests, proxy client IP handling, cookies and domain redirects before any traffic change. The static release is the rollback path.

## CV entry

Implemented targeted React 19 SSR for a Turkish venue review platform using Vite, Node.js, FastAPI and PostgreSQL. Added publication-aware sitemaps, canonical URLs, JSON-LD and responsive WebP delivery. An optional SSR build exposed all seven venue links in initial HTML. The static release replay reduced the seven 480 px cover files by 71% compared with the originals. Verified the implementation with 664 automated tests.
