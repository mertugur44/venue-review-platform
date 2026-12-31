import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { analytics } from './analytics'
import type { PlacePage, VenuePage } from './api'
import { catalogueRoute, routeFor } from './routes'
import { TadimetreWordmark } from './components'
import { Link, useLocation } from './navigation'
import { CityNavigation, DetailPage, HomePage, NotFound, useCatalogue } from './pages'
import { PrivacyPage, useCookiePreferences } from './privacy'
import './design-system.css'
import './styles.css'

const AdminApp = lazy(() => import('./admin'))
const Assistant = lazy(() => import('./assistant').then(module => ({ default: module.Assistant })))

export interface InitialPage {
  location: string
  catalogue?: PlacePage
  venue?: VenuePage
  missing?: boolean
  revalidate?: boolean
  snapshotAt?: string
}

function ClientAssistant({ isHome }: { isHome: boolean }) {
  const [mounted, setMounted] = useState(false)
  useEffect(() => setMounted(true), [])
  return mounted ? <Suspense fallback={null}><Assistant isHome={isHome} /></Suspense> : null
}

export function App({ initial }: { initial?: InitialPage }) {
  const location = useLocation(initial?.location)
  const [snapshot, setSeed] = useState(initial)
  const seed = snapshot?.location === location ? snapshot : undefined
  useEffect(() => {
    if (snapshot && !seed) setSeed(undefined)
  }, [snapshot, seed])
  const { pathname, search, placeId, page } = routeFor(location)
  const isHome = page === 'home'
  const isAdmin = page === null
  const isPrivacy = page === 'privacy'
  const isVenue = page === 'venue' && !seed?.missing
  const { resultsUrl } = catalogueRoute(search)
  const home = useCatalogue(search, isHome, seed?.catalogue, Boolean(seed?.revalidate), seed?.snapshotAt)
  const { banner, footer } = useCookiePreferences()
  useLayoutEffect(() => analytics.sync(location, page), [location, page])
  const main = useRef<HTMLElement>(null)
  const previousPath = useRef(pathname)
  const previousResults = useRef(resultsUrl)

  useEffect(() => {
    if (isHome && previousPath.current === pathname && previousResults.current !== resultsUrl) {
      document.getElementById('results-title')?.focus()
    }
    previousResults.current = resultsUrl
    if (previousPath.current !== pathname) {
      previousPath.current = pathname
      main.current?.focus({ preventScroll: true })
      window.scrollTo(0, 0)
    }
  }, [pathname, resultsUrl, isHome])

  if (isAdmin) {
    return (
      <Suspense fallback={<main className="site-width">Yükleniyor…</main>}>
        <AdminApp pathname={pathname.replace(/\/$/, '')} search={search} />
      </Suspense>
    )
  }

  return (
    <div className={isHome ? 'public-site public-home' : 'public-site'}>
      <header className="site-header">
        <div className="site-width">
          <TadimetreWordmark href="/" />
          {isHome && <CityNavigation search={search} catalogue={home.catalogue} />}
        </div>
      </header>
      {banner}
      <main ref={main} tabIndex={-1} className="site-width">
        {isHome ? <HomePage search={search} {...home} /> : (
          <div className="detail-shell">
            <Link className="back-link" href={`/${search}`}>
              <span className="back-link-icon" aria-hidden="true">←</span>
              Mekanlara dön
            </Link>
            {isPrivacy ? <PrivacyPage /> : isVenue
              ? <DetailPage id={placeId} key={placeId} search={search} initial={seed?.venue} />
              : <NotFound />}
          </div>
        )}
      </main>
      {footer}
      <ClientAssistant isHome={isHome} />
    </div>
  )
}
