import { lazy, StrictMode, Suspense, useEffect, useLayoutEffect, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import { analytics, isAdminPath, type AnalyticsPage } from './analytics'
import { getFilterOptions, maxApiInteger } from './api'
import { Assistant } from './assistant'
import { TadimetreWordmark } from './components'
import { Link, useLocation } from './navigation'
import { CityNavigation, DetailPage, HomePage, NotFound, useRequest } from './pages'
import { PrivacyPage, useCookiePreferences } from './privacy'
import './design-system.css'
import './styles.css'

const AdminApp = lazy(() => import('./admin'))

function App() {
  const location = useLocation()
  const queryStart = location.indexOf('?')
  const pathname = queryStart === -1 ? location : location.slice(0, queryStart)
  const search = queryStart === -1 ? '' : location.slice(queryStart)
  const placeId = Number(/^\/mekanlar\/([1-9]\d*)\/?$/.exec(pathname)?.[1])
  const isHome = pathname === '/'
  const catalogue = useRequest(getFilterOptions, isHome)
  const isAdmin = isAdminPath(pathname)
  const isPrivacy = /^\/gizlilik\/?$/.test(pathname)
  const isVenue = Number.isInteger(placeId) && placeId <= maxApiInteger
  const page: AnalyticsPage | null = isAdmin ? null : isHome ? 'home' : isPrivacy ? 'privacy' : isVenue ? 'venue' : 'not-found'
  const { banner, footer } = useCookiePreferences()
  useLayoutEffect(() => analytics.sync(location, page), [location, page])
  const main = useRef<HTMLElement>(null)
  const previousPath = useRef(pathname)

  useEffect(() => {
    if (previousPath.current !== pathname) {
      previousPath.current = pathname
      main.current?.focus({ preventScroll: true })
      window.scrollTo(0, 0)
    }
  }, [pathname])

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
          {isHome && <CityNavigation search={search} catalogue={catalogue} />}
        </div>
      </header>
      {banner}
      <main ref={main} tabIndex={-1} className="site-width">
        {isHome ? <HomePage search={search} catalogue={catalogue} /> : (
          <div className="detail-shell">
            <Link className="back-link" href={`/${search}`}>
              <span className="back-link-icon" aria-hidden="true">←</span>
              Mekanlara dön
            </Link>
            {isPrivacy ? <PrivacyPage /> : isVenue
              ? <DetailPage id={placeId} key={placeId} />
              : <NotFound />}
          </div>
        )}
      </main>
      {footer}
      <Assistant isHome={isHome} />
    </div>
  )
}

const root = document.getElementById('root')
if (root === null) {
  throw new Error('Uygulama kök öğesi bulunamadı.')
}

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
