import { lazy, StrictMode, Suspense, useEffect, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import { maxApiInteger } from './api'
import { Link, useLocation } from './navigation'
import { DetailPage, HomePage, NotFound } from './pages'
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
  const main = useRef<HTMLElement>(null)
  const previousPath = useRef(pathname)

  useEffect(() => {
    if (previousPath.current !== pathname) {
      previousPath.current = pathname
      main.current?.focus({ preventScroll: true })
      window.scrollTo(0, 0)
    }
  }, [pathname])

  if (pathname === '/admin' || pathname.startsWith('/admin/')) {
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
          <Link href="/" className="wordmark" aria-label="Tadimetre">
            <span aria-hidden="true">tadi</span>
            <span aria-hidden="true">metre</span>
          </Link>
        </div>
      </header>
      <main ref={main} tabIndex={-1} className="site-width">
        {isHome ? <HomePage search={search} /> : (
          <div className="detail-shell">
            <Link className="back-link" href={`/${search}`}>
              <span className="back-link-icon" aria-hidden="true">←</span>
              Mekanlara dön
            </Link>
            {Number.isInteger(placeId) && placeId <= maxApiInteger
              ? <DetailPage id={placeId} key={placeId} />
              : <NotFound />}
          </div>
        )}
      </main>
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
