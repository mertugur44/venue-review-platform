# Render Static Site release verification

## Production release

| Evidence | Result for `a218469` |
| --- | --- |
| Owner confirmation | Free Render Static Site deployed. All seven scoped rewrites are active, the catch-all is removed and frontend Auto-Deploy is back to **On Commit**. |
| Manual checks | The owner confirmed visual and navigation checks passed. Separate hydration diagnostics and live GA4 consent traces are unrecorded. |
| Public HTTP checks | Homepage, privacy, admin login and all seven venue routes returned 200. Admin HTML has `noindex,nofollow`. Unknown paths and missing assets returned 404. The venue wildcard still returns 200 for invalid IDs. |
| Discovery | [Robots](https://tadimetre.com/robots.txt) allows crawling and declares the [sitemap](https://tadimetre.com/sitemap.xml). The XML matched the API response and all seven `lastmod` values matched the catalogue. |
| Search Console | The owner confirmed sitemap acceptance and eight discovered URLs. The homepage and `/mekanlar/2` were already indexed. Recrawling was requested for both. Indexing for `/mekanlar/3` through `/mekanlar/8` remains unverified. |
| GA4 and assistant | Four automated GA4 tests passed. The assistant JS and CSS returned 200. Hosted AI response verification is a separate task. |
| Performance | The [performance report](performance-verification.md) records the linked baselines and 12 post-release lab runs. Real-user Core Web Vitals data remains unavailable. |

## Pre-release artifact

The candidate used the existing free Render Static Site architecture. The production baseline was the owner's reported frontend commit `d5f5752`. The candidate worktree started from `main` at `d582d48`. The local tests ran independently of Render.

Run `npm ci && npm run build` in `frontend/`. Only `dist/` is published. It contains `index.html`, `gizlilik.html`, `404.html`, `app.html`, `admin.html`, `robots.txt`, the favicon and hashed assets. Vite's build-time React renderer is in `dist-ssr/` outside the publish directory. There is no start command, second service or live catalogue request at build time.

Run `node --test tests/static.test.mjs tests/client-seo.test.mjs tests/analytics.test.mjs` from `frontend/` after building. The static tests inspect the published files. The client tests compile the metadata module and exercise its head-writing logic with an in-memory test object. The GA4 tests exercise consent and sanitized analytics behavior. The optional Node.js server is tested independently by `node --test tests/seo.test.mjs`.

The HTTP replay served the actual `dist/` files from a loopback static server and simulated the Render rules below, including file precedence. Requests for `/api/*` and `/sitemap.xml` reached the real candidate FastAPI application on a separate local port. The disposable PostgreSQL database held seven public venue records, synthetic reviewer labels and the nine original public WebP files. The optional Node.js server was absent from this replay.

## Baseline and local static replay

| Check | Production baseline `d5f5752` | Local static artifact and simulated rewrites |
| --- | --- | --- |
| Homepage HTML | 739 bytes, empty root | 6,399 bytes, one H1, search form, privacy link, canonical and WebSite JSON-LD |
| Venue links in initial homepage HTML | 0 | 0. React fetches the catalogue and creates the links. |
| Seven venue documents | Identical generic shell | Identical 2,931-byte shell. No initial venue canonical or JSON-LD. |
| Privacy page | Generic shell | Rendered H1, copy and self-canonical |
| Robots | HTTP 404 | HTTP 200, plain text with the apex sitemap |
| Sitemap | HTTP 200, HTML | HTTP 200, XML, eight URLs, `no-store` |
| Unknown path outside scoped routes | HTTP 200 | Simulated HTTP 404 using the 404 document |
| Missing or malformed venue | HTTP 200 | HTTP 200 shell, then a missing page with `noindex,follow` |
| Missing venue API | HTTP 404 | HTTP 404 |
| Admin login | Generic shell | Dedicated HTML with `noindex,nofollow` |

The app makes one catalogue request containing filter options and reviewer selections. The seven-record response measured 6,744 uncompressed bytes. The former path made two listing requests and up to seven additional requests as cards entered the viewport. This comparison counts data calls, excluding images and other assets. The build's main JS and CSS totalled 297,754 uncompressed bytes. The separate assistant JavaScript and CSS totalled 39,032 bytes and load after the initial app. The [performance report](performance-verification.md) records the measurements, production Lighthouse data and limits of comparison. Actual CDN compression and page-load timings depend on delivery conditions.

The seven original covers totalled 1,488,430 bytes. Through the static site's API rewrite, the 480 px variants totalled 431,948 bytes, a 71.0% reduction. The first cover went from 519,388 to 80,192 bytes. The 800 px variants totalled 1,113,340 bytes, a 25.2% reduction. The 1200 px setting returned the original files in this sample. These are fixed-width file comparisons. The device, pixel density, viewport and lazy loading determine actual transfer. The original lightbox photos remain available.

### Freshness and indexing

The local sitemap contained exactly the apex homepage and the seven published evaluation URLs. Editing a review changed its API text and `lastmod`. Moving it to draft removed the URL from the sitemap and the card from the catalogue. The detail, combined page, reviews and thumbnail endpoints returned 404. Republishing restored the URL. Deletion removed it again. The static homepage file stayed byte-identical through all four changes. Already-open pages need a new fetch to see changes.

The initial document for any homepage query is the same as `/`. On the client, search, city, district, category, score filters, empty later pages and nonstandard offsets receive `noindex,follow`. Valid unfiltered pagination receives a self-canonical. Tracking parameters are excluded from the canonical. The browser must run JavaScript for these changes.

The venue shell starts without an indexing exclusion. The homepage and venue shell start a public data request before the main bundle. The client consumes the matching response once. A successful response supplies a Turkish title, review-based description, an absolute canonical without filter context or trailing slash, and venue JSON-LD. Review markup requires a public author and review text. The page uses the score of the selected evaluation. The client tests confirmed that loading and temporary failures avoid `noindex`, and that confirmed 404s remove canonical and structured data and add `noindex,follow`. Google can skip rendering if it sees `noindex` too early. [Google JavaScript SEO](https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics)

The wildcard `/mekanlar/*` is the remaining soft-404 risk. Render cannot determine whether the ID exists from a static file. The simulated well-known ARD and AI catalog probes returned 404. The simulated `/mekanlar/1` and `/mekanlar/abc` returned 200 even though neither represented a public venue. In production, `/mekanlar/abc` and `/mekanlar/2147483647` returned the same 2,931-byte HTML shell as a valid venue. The missing record's API returned 404. The client sets `noindex,follow` for confirmed missing records. The production `/not-found` route returned 404 with the dedicated HTML document. A cold backend can delay sitemap and catalogue responses. [Render rewrite matching](https://render.com/docs/redirects-rewrites)

## Release and rollback

Use this procedure for future deployments. The seven rules below are active for the deployed release.

### Before release

1. Capture the PageSpeed baseline below. Record the currently active frontend and backend deploy IDs and check that both have eligible rollback targets. Save the active rewrite rules. For the original rollout the frontend baseline was `d5f5752`. Verify the backend deploy independently.
2. After explicit deployment approval, coordinate the two services before merging to `main`. If both services auto-deploy from that branch, temporarily pause frontend auto-deploy so it cannot switch before the API is ready. Record the original auto-deploy settings.
3. Deploy the backend first. Check the public backend's `/api/v1/places/catalogue?limit=13&offset=0`, `/api/v1/places/sitemap.xml`, a live venue using `/api/v1/places/2/page` and a managed photo with `?width=480`. Require JSON, XML, a current public record and WebP respectively. Confirm that a missing ID returns 404. If the backend is waking, retry after it is ready. Stop if any contract check fails.
4. Deploy the approved frontend commit, keeping the Static Site on `main`, root `frontend`, build command `npm ci && npm run build`, publish directory `dist`, no start command, existing GA4 configuration, custom domain and apex redirect. Keep the original catch-all until the new files are available. Check `/app.html`, `/admin.html`, `/gizlilik.html` and `/robots.txt` before changing the routes.

### Exact Render rules

Replace the existing rules with the ordered list below. All actions are **Rewrite**. Keep the existing API rule. Remove `/* → /index.html` last, after the scoped rules are in place. No custom header or cache changes are needed. The separate admin document supplies its own indexing directive. [Render rules](https://render.com/docs/redirects-rewrites)

| Order | Source | Destination |
| ---: | --- | --- |
| 1 | `/api/*` | `https://tadimetre-backend.onrender.com/api/*` |
| 2 | `/sitemap.xml` | `https://tadimetre-backend.onrender.com/api/v1/places/sitemap.xml` |
| 3 | `/gizlilik` | `/gizlilik.html` |
| 4 | `/gizlilik/` | `/gizlilik.html` |
| 5 | `/admin` | `/admin.html` |
| 6 | `/admin/*` | `/admin.html` |
| 7 | `/mekanlar/*` | `/app.html` |

Check the public hostname immediately. Use GET requests and inspect status, content type and body. The sitemap must contain XML and absolute published URLs. Robots must be plain text. Verify the homepage, privacy, admin login, a valid venue, missing ID, an unknown route outside the venue wildcard and a missing asset. Confirm the www and HTTP redirects. Verify the manual checks below. Restore the prior auto-deploy state after the release is stable. Submit the sitemap in Search Console only after the apex URL passes the XML check.

### Rollback

If the new frontend fails, restore the catch-all after the API rule. Remove the new scoped HTML rewrites before rolling back the frontend so the old artifact can serve its original routes. Retain the sitemap rewrite only while the new backend is serving valid XML. Roll back the frontend to its previous successful deploy and verify public pages, admin login and the original API. The additive backend can stay in place if healthy.

If the backend also needs rollback, restore the original frontend first, then remove the sitemap rewrite and roll back the backend to its recorded previous deploy. The original rules in order were `/api/* → https://tadimetre-backend.onrender.com/api/*` and `/* → /index.html`, both Rewrite. A Render rollback leaves static rewrite and header settings in place and disables automatic deployments. Verify those settings separately before resuming automatic releases. [Render rollback behavior](https://render.com/docs/rollbacks)

## Manual visual and hydration verification

Use a private window with developer tools open. Compare the current site and the approved candidate at 390 px and 1440 px widths. Save screenshots at the same scroll position. Perform the checks manually.

1. Hard reload `/` with the console and network panels open. Check the initial heading, filter controls, city navigation, card grid, 4:3 covers, score meter and cookie panel. Confirm there is no horizontal overflow or overlap. The first response should contain the heading and a loading area. After React starts, check that the catalogue request succeeds and cards appear once. Look for hydration mismatch messages, duplicate roots, failed assets or an endless loading state. Check the privacy page the same way.
2. Open a venue directly and through a card. Compare the gallery crop, focal framing, rating path, review, reviewer, dates and lightbox. Check keyboard navigation and mobile swiping. Select another reviewer where available. Apply city, category and score filters, navigate to a venue, then use the back link and browser back button. Confirm the filters and scroll behavior.
3. Compare View Source with the Elements panel after loading. On the homepage expect one canonical and WebSite JSON-LD in the source. On a venue expect an initially empty root. After loading, inspect one title, one description, one clean canonical and one JSON-LD script. Check that the author, text and rating match the selected evaluation. Verify a filtered page has `noindex,follow`, a missing venue has no canonical or review data, and the admin login has `noindex,nofollow` in its source.
4. Check image requests in the network panel. Record the selected width and transfer size. The gallery uses captions or a venue-specific fallback for alt text. Check that the full-size lightbox still uses the original. In an authorized test environment, add and edit a photo caption and verify that the public gallery reflects it after reload.
5. In a fresh session decline analytics and check that GA4 does not send events. In a separate fresh session grant consent and check one manual page view per navigation and one venue view per successful detail visit. Verify sanitized route labels and absence of search text or venue names in measurement requests. Check that consent withdrawal stops events and that admin routes send none. Avoid capturing credentials or cookies in screenshots.

## PageSpeed Insights measurement procedure

The [recorded baseline](performance-verification.md) contains both supplied and independently inspected reports. For a repeat baseline, manually analyze [the homepage](https://pagespeed.web.dev/analysis?url=https%3A%2F%2Ftadimetre.com%2F) and [venue 2](https://pagespeed.web.dev/analysis?url=https%3A%2F%2Ftadimetre.com%2Fmekanlar%2F2) on PageSpeed Insights. Record the deployment ID, time, URL, device, test link and whether the backend was recently active. Run three measurements per URL and device. Record individual runs and use the median for lab comparisons. Repeat the same procedure after release. Keep any first cold response visible in the record.

Capture the lab Performance and SEO scores, LCP, CLS, Total Blocking Time, First Contentful Paint, Speed Index, transferred bytes, request count and LCP element. Record the field coverage separately as URL, origin or unavailable. If available, capture 75th-percentile LCP, INP and CLS along with the collection dates. Field data covers a trailing 28-day period. Compare matching scopes and avoid treating lab Total Blocking Time as field INP. The owner reported insufficient field data at baseline. [PageSpeed Insights methodology](https://developers.google.com/speed/docs/insights/v5/about)

For `a218469`, the [post-release results](performance-verification.md) compare one linked baseline per profile with three post-release runs. Cold-start status was unknown. The six reports contained both device profiles and insufficient CrUX data for a field assessment.
