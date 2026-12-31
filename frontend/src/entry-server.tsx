import { StrictMode } from 'react'
import { renderToStaticMarkup, renderToString } from 'react-dom/server'
import { App, type InitialPage } from './app'
import { ApiError, getPlace, getPlaceReviews, getPlaces, type PlacePage } from './api'
import { resolvePhotoSources } from './photo-layout'
import { catalogueRoute, pageSize, routeFor } from './routes'
import { adminSeo, homeSeo, missingSeo, privacySeo, reviewAuthor, serialize, venueSeo, type Seo } from './seo'

export { routeFor }
export { photoLayout } from './photo-layout'

interface CoverPreload {
  href?: string
  imageSrcSet?: string
  imageSizes?: string
}

function coverPreloadFor(initial: InitialPage): CoverPreload | undefined {
  const firstPlace = initial.venue?.place ?? initial.catalogue?.items?.[0]
  const cover = firstPlace?.photos?.find(photo => photo.url || photo.thumbnail_urls)
  if (!cover) return undefined
  const frame = initial.venue ? 'gallery' : 'card'
  const sources = resolvePhotoSources(cover, frame, true)
  if (!sources) return undefined
  if (sources.srcSet && sources.sizes) {
    return { imageSrcSet: sources.srcSet, imageSizes: sources.sizes }
  }
  return { href: sources.src }
}

function head(seo: Seo, preload?: CoverPreload) {
  return renderToStaticMarkup(<>
    <title>{seo.title}</title>
    <meta name="description" content={seo.description} />
    {seo.canonical && <link rel="canonical" href={seo.canonical} />}
    {seo.noindex && <meta name="robots" content={seo.nofollow ? 'noindex,nofollow' : 'noindex,follow'} />}
    {preload && (
      <link
        rel="preload"
        as="image"
        data-cover-preload="1"
        fetchPriority="high"
        href={preload.href}
        imageSrcSet={preload.imageSrcSet}
        imageSizes={preload.imageSizes}
      />
    )}
    {seo.structured && <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serialize(seo.structured) }} />}
  </>)
}

function withHead(template: string, seo: Seo, preload?: CoverPreload) {
  return template
    .replace(/<meta name="description"[^>]*>/, '')
    .replace(/<title>.*?<\/title>/, '')
    .replace('<!--page-head-->', () => head(seo, preload))
}

function renderDocument(template: string, initial: InitialPage, seo: Seo) {
  const body = renderToString(<StrictMode><App initial={initial} /></StrictMode>)
  return withHead(template, seo, coverPreloadFor(initial))
    .replace('<div id="root"></div>', () =>
      '<div id="root">' + body + '</div><script type="application/json" id="initial-page">' + serialize(initial) + '</script>')
}

export function renderStaticPages(template: string, options?: { catalogue?: PlacePage; snapshotAt?: string }) {
  const homeInitial: InitialPage = options?.catalogue
    ? {
      location: '/',
      catalogue: options.catalogue,
      revalidate: true,
      snapshotAt: options.snapshotAt ?? new Date().toISOString(),
    }
    : { location: '/' }
  return {
    'index.html': renderDocument(template, homeInitial, homeSeo('', options?.catalogue)),
    'gizlilik.html': renderDocument(template, { location: '/gizlilik' }, privacySeo),
    '404.html': renderDocument(template, { location: '/404', missing: true }, missingSeo),
    'app.html': template,
    'admin.html': withHead(template, adminSeo).replace(/<link rel="preload" as="font"[^>]*>/g, ''),
  }
}

export async function renderPage(template: string, location: string, backend: string, signal: AbortSignal) {
  const route = routeFor(location)
  const initial: InitialPage = { location }
  let seo = missingSeo
  let status = 200
  if (route.page === 'home') {
    const { filters, offset } = catalogueRoute(route.search)
    initial.catalogue = await getPlaces(filters, pageSize + 1, offset, signal, backend)
    seo = homeSeo(route.search, initial.catalogue)
  } else if (route.page === 'privacy') {
    seo = privacySeo
  } else if (route.page === 'venue') {
    try {
      const [place, { reviews }] = await Promise.all([
        getPlace(route.placeId, signal, backend), getPlaceReviews(route.placeId, signal, backend),
      ])
      const author = reviewAuthor(reviews, place.id)
      initial.venue = { place, reviews }
      seo = venueSeo(place, author)
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 404)) throw error
      initial.missing = true
      status = 404
    }
  } else {
    status = 404
  }

  return { status, html: renderDocument(template, initial, seo) }
}
