import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent, type ReactNode, type RefObject } from 'react'
import { analytics } from './analytics'
import { ApiError, RequestTimeoutError, filterLimits, filterValueKey, filterOptions, getVenuePage, getPlaces, maxApiInteger, minimumScoreOptions, scoreDimensions, scoreFilterKey, type Filters, type Place, type PlacePage, type VenuePage, type ScoreDimension } from './api'
import { displayLabel, PhotoGallery, PlaceCard, PlaceCardSkeletonGrid, StatusPanel, TadimetreScore, VisitDate } from './components'
import { PublicPhotoGallery } from './public-photo-gallery'
import { Link, navigate } from './navigation'
import { catalogueRoute, listUrl, pageSize, readFilters } from './routes'
import { homeSeo, missingSeo, reviewAuthor, useSeo, venuePageSeo } from './seo'

const updateDateFormat = new Intl.DateTimeFormat('tr-TR', { dateStyle: 'long', timeZone: 'Europe/Istanbul' })

type RequestState<T> =
  | { status: 'loading' }
  | { status: 'success'; data: T }
  | { status: 'error'; error: unknown }

const defaultRequestTimeoutMs = 60_000
export const maxUnverifiedSnapshotAgeMs = 6 * 60 * 60 * 1000

export function isSnapshotExpired(snapshotAt: string | undefined, maxAgeMs = maxUnverifiedSnapshotAgeMs, nowMs = Date.now()) {
  if (!snapshotAt) return true
  const parsed = Date.parse(snapshotAt)
  if (!Number.isFinite(parsed)) return true
  return nowMs - parsed > maxAgeMs
}

export function snapshotRemainingMs(snapshotAt: string | undefined, maxAgeMs = maxUnverifiedSnapshotAgeMs, nowMs = Date.now()) {
  if (!snapshotAt) return 0
  const parsed = Date.parse(snapshotAt)
  if (!Number.isFinite(parsed)) return 0
  return Math.max(0, parsed + maxAgeMs - nowMs)
}

export function useRequest<T>(
  load: (signal: AbortSignal) => Promise<T>,
  enabled = true,
  initial?: T,
  revalidate = false,
  timeoutMs = defaultRequestTimeoutMs,
  snapshotAt?: string,
) {
  const [state, setState] = useState<RequestState<T>>(() => initial === undefined
    ? { status: 'loading' }
    : { status: 'success', data: initial })
  const [revalidationFailed, setRevalidationFailed] = useState(false)
  const [verifiedLive, setVerifiedLive] = useState(() => initial !== undefined && !revalidate)
  const seeded = useRef(initial !== undefined ? load : null)
  const loadedFor = useRef<((signal: AbortSignal) => Promise<T>) | null>(initial !== undefined ? load : null)
  const verifiedLiveRef = useRef(initial !== undefined && !revalidate)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (!enabled) {
      seeded.current = null
      loadedFor.current = null
      verifiedLiveRef.current = false
      setVerifiedLive(false)
      setRevalidationFailed(false)
      return
    }
    const isSeededInitial = seeded.current === load && attempt === 0
    if (isSeededInitial && !revalidate) return
    seeded.current = null

    const background = revalidate && loadedFor.current === load
    if (!background) {
      loadedFor.current = null
      verifiedLiveRef.current = false
      setVerifiedLive(false)
      setState({ status: 'loading' })
      setRevalidationFailed(false)
    }

    const controller = new AbortController()
    let timedOut = false
    const timer = timeoutMs > 0 ? setTimeout(() => {
      timedOut = true
      controller.abort()
    }, timeoutMs) : undefined

    load(controller.signal).then(
      (data) => {
        if (timer !== undefined) clearTimeout(timer)
        if (!controller.signal.aborted) {
          loadedFor.current = load
          verifiedLiveRef.current = true
          setVerifiedLive(true)
          setState({ status: 'success', data })
          setRevalidationFailed(false)
        }
      },
      (error: unknown) => {
        if (timer !== undefined) clearTimeout(timer)
        const resolvedError = timedOut ? new RequestTimeoutError() : error
        if (controller.signal.aborted && !timedOut) return
        if (background && (verifiedLiveRef.current || !isSnapshotExpired(snapshotAt))) {
          setRevalidationFailed(true)
        } else {
          loadedFor.current = null
          setRevalidationFailed(false)
          setState({ status: 'error', error: resolvedError })
        }
      },
    )
    return () => {
      if (timer !== undefined) clearTimeout(timer)
      controller.abort()
    }
  }, [load, attempt, enabled, revalidate, timeoutMs, snapshotAt])

  // Re-evaluate unverified static snapshots while the tab remains open after a failed refresh.
  useEffect(() => {
    if (!enabled || !revalidate || verifiedLive || !revalidationFailed || state.status !== 'success') return
    const remaining = snapshotRemainingMs(snapshotAt)
    const expire = () => {
      loadedFor.current = null
      setRevalidationFailed(false)
      setState({ status: 'error', error: new RequestTimeoutError('Snapshot expired') })
    }
    if (remaining === 0) {
      expire()
      return
    }
    const timer = setTimeout(expire, remaining)
    return () => clearTimeout(timer)
  }, [enabled, revalidate, verifiedLive, revalidationFailed, state.status, snapshotAt])

  function retry() {
    setRevalidationFailed(false)
    setState((current) => current.status === 'success' ? current : { status: 'loading' })
    setAttempt((previous) => previous + 1)
  }

  return {
    state,
    retry,
    revalidationFailed,
    snapshotPending: revalidate && !verifiedLive && state.status === 'success',
  }
}

function filterValues(values: string[], selected?: string) {
  if (!selected || values.includes(selected)) return values
  const key = filterValueKey(selected)
  const match = values.find((value) => filterValueKey(value) === key)
  return match ? values.map((value) => value === match ? selected : value) : [selected, ...values]
}

type Catalogue = { state: RequestState<ReturnType<typeof filterOptions>>; retry: () => void }

export function CityNavigation({ search, catalogue }: { search: string; catalogue: Catalogue }) {
  if (catalogue.state.status !== 'success') return null
  const { cities } = catalogue.state.data
  if (!cities.length) return null

  const city = readFilters(new URLSearchParams(search)).city
  const active = city ? filterValueKey(city) : cities.length === 1 ? filterValueKey(cities[0]) : null

  return (
    <nav className="city-navigation" aria-label="Şehirler">
      {cities.map((name) => (
        <Link
          key={name}
          href={listUrl({ city: name })}
          aria-current={filterValueKey(name) === active ? 'location' : undefined}
          onClick={() => analytics.track('filter_use')}
        >
          {displayLabel(name)}
        </Link>
      ))}
    </nav>
  )
}

function FilterForm({ filters, catalogue }: { filters: Filters; catalogue: Catalogue }) {
  const { state, retry } = catalogue
  const options = state.status === 'success' ? state.data : null
  const districts = !options ? [] : filters.city
    ? [...(options.districts.get(filterValueKey(filters.city)) ?? [])]
    : [...new Set([...options.districts.values()].flatMap((values) => [...values]))]
  districts.sort((a, b) => a.localeCompare(b, 'tr'))
  const filterUrl = listUrl(filters)
  const activeScoreCount = scoreDimensions.filter((dimension) => filters[scoreFilterKey(dimension)]).length

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const nextFilters = readFilters(new FormData(event.currentTarget))
    if (Object.keys(nextFilters).length > 0) analytics.track('filter_use')
    navigate(listUrl(nextFilters))
  }

  return (
    <form key={filterUrl} className="filters" role="search" aria-label="Mekan filtreleri" onSubmit={applyFilters}>
      {filters.city && <input type="hidden" name="city" value={filters.city} />}
      <div className="filter-fields ui-fields">
        <label>
          Mekan ara
          <input name="q" type="search" maxLength={filterLimits.q} defaultValue={filters.q} placeholder="Mekan adı veya anahtar kelime" />
        </label>
        <label>
          İlçe
          <select name="district" defaultValue={filters.district ?? ''} disabled={state.status !== 'success' && !filters.district}>
            <option value="">Tüm ilçeler</option>
            {filterValues(districts, filters.district).map((district) => (
              <option key={district} value={district}>{displayLabel(district)}</option>
            ))}
          </select>
        </label>
        <label>
          Kategori
          <select name="category" defaultValue={filters.category ?? ''} disabled={state.status !== 'success' && !filters.category}>
            <option value="">Tüm kategoriler</option>
            {filterValues(options?.categories ?? [], filters.category).map((category) => (
              <option key={category} value={category}>{displayLabel(category)}</option>
            ))}
          </select>
        </label>
        <button className="ui-button ui-button--primary" type="submit">Ara</button>
      </div>
      <div className="filter-actions">
        <details className="score-filters">
          <summary>Detaylı filtreler{activeScoreCount > 0 && <span>{activeScoreCount} aktif</span>}</summary>
          <div className="score-filter-fields ui-fields">
            {detailScoreLabels.map(([dimension, label]) => {
              const name = scoreFilterKey(dimension)
              return (
                <label key={dimension}>
                  {label}
                  <select name={name} defaultValue={filters[name] ?? ''}>
                    <option value="">Fark etmez</option>
                    {minimumScoreOptions.map((score) => <option key={score} value={score}>{score === '5' ? score : score + '+'}</option>)}
                  </select>
                </label>
              )
            })}
            <button className="ui-button ui-button--primary" type="submit">Puan filtrelerini uygula</button>
          </div>
        </details>
        {filterUrl !== '/' && <Link className="text-link filter-clear" href="/">Filtreleri temizle</Link>}
      </div>
      {state.status === 'error' && (
        <p className="filter-feedback" role="status">
          İlçe ve kategori seçenekleri yüklenemedi. <button type="button" className="text-link" onClick={retry}>Tekrar dene</button>
        </p>
      )}
    </form>
  )
}

function PlaceResults({ filters, offset, results }: {
  filters: Filters; offset: number; results: ReturnType<typeof useRequest<PlacePage>>
}) {
  const { state, retry, revalidationFailed, snapshotPending } = results

  if (state.status === 'loading') {
    return <PlaceCardSkeletonGrid />
  }
  if (state.status === 'error') {
    const timedOut = state.error instanceof RequestTimeoutError
    return (
      <StatusPanel error>
        <p>{timedOut ? 'Sunucu yanıt vermedi. Bağlantı zaman aşımına uğradı.' : 'Mekanlar yüklenemedi.'}</p>
        <button type="button" className="text-link" onClick={retry}>Tekrar dene</button>
      </StatusPanel>
    )
  }

  const items = state.data.items.slice(0, pageSize)
  const hasNext = state.data.items.length > pageSize && offset + pageSize <= maxApiInteger
  const from = listUrl(filters, offset).slice(1)

  return (
    <>
      {revalidationFailed && (
        <p className="revalidation-notice" role="status">
          Güncel liste şu an doğrulanamadı; son yayınlanan mekanlar gösteriliyor.{' '}
          <button type="button" className="text-link" onClick={retry}>Tekrar dene</button>
        </p>
      )}
      {items.length ? (
        <div className="card-grid">
          {items.map((place, index) => (
            <PlaceCard key={place.id} place={place} from={from} first={index === 0} reviewPending={snapshotPending} />
          ))}
        </div>
      ) : (
        <StatusPanel>
          {Object.keys(filters).length > 0 || offset > 0
            ? 'Bu aramayla eşleşen mekan bulunamadı.'
            : 'Henüz yayınlanmış mekan yok.'}
        </StatusPanel>
      )}
      {(offset > 0 || hasNext) && (
        <nav className="pagination" aria-label="Sonuç sayfaları">
          {offset > 0 && <Link href={listUrl(filters, Math.max(0, offset - pageSize))}>← Önceki</Link>}
          {items.length > 0 && <span>{offset + 1}–{offset + items.length}</span>}
          {hasNext && <Link href={listUrl(filters, offset + pageSize)}>Sonraki →</Link>}
        </nav>
      )}
    </>
  )
}

export function useCatalogue(
  search: string,
  enabled: boolean,
  initial?: PlacePage,
  revalidate = false,
  snapshotAt?: string,
) {
  const { resultsUrl } = catalogueRoute(search)
  const load = useMemo(() => {
    const { filters, offset } = catalogueRoute(resultsUrl.slice(1))
    return (signal: AbortSignal) => getPlaces(filters, pageSize + 1, offset, signal)
  }, [resultsUrl])
  const results = useRequest(load, enabled, initial, revalidate, defaultRequestTimeoutMs, snapshotAt)
  const { state, retry } = results
  const catalogue: Catalogue = {
    state: state.status === 'success' ? { status: 'success', data: filterOptions(state.data.options) } : state,
    retry,
  }
  return { results, catalogue }
}

export function HomePage({ search, results, catalogue }: { search: string } & ReturnType<typeof useCatalogue>) {
  const { filters, offset } = catalogueRoute(search)
  const { state } = results
  useSeo(homeSeo(search, state.status === 'success' ? state.data : undefined))

  return (
    <>
      <section className="intro" aria-labelledby="page-title">
        <h1 id="page-title">Gitmeye değer mi?</h1>
        <p>Lezzet, fiyat, ortam ve konum açısından mekân değerlendirmeleri.</p>
        <FilterForm filters={filters} catalogue={catalogue} />
      </section>
      <section className="results" aria-labelledby="results-title">
        <div className="section-heading">
          <h2 id="results-title" tabIndex={-1}>Mekanlar</h2>

        </div>
        <PlaceResults filters={filters} offset={offset} results={results} />
      </section>
    </>
  )
}

const detailScoreLabels: ReadonlyArray<readonly [ScoreDimension, string]> = [
  ['taste_score', 'Lezzet'],
  ['price_score', 'Fiyat'],
  ['atmosphere_score', 'Ortam'],
  ['location_score', 'Konum'],
]

const compactScoreRoad = {
  width: 340,
  height: 96,
  path: 'M -24 51 C 1 51 14 49 26 42 C 30 39 33 36 37.4 34 C 60 20 92 23 112.2 23 C 141 23 146 68 187 68 S 228 24 261.8 24 C 284 24 283 62 303 62',
  stops: [[37.4, 34, 31], [112.2, 23, 33], [187, 68, 18], [261.8, 24, 46]],
  finish: { x: 303, y: 62, poleHeight: 57, size: 34 },
}

function desktopScoreRoad(width: number, finishSpace: number) {
  const roadWidth = width - finishSpace
  const stops = [
    [roadWidth * .12, 25, 40],
    [roadWidth * .38, 96, 25],
    [roadWidth * .64, 25, 40],
    [roadWidth * .88, 96, 25],
  ]
  const finish = { x: roadWidth, y: 88, poleHeight: 79, size: 48 }
  const firstX = stops[0][0]
  const curves = [...stops.slice(1), [finish.x, finish.y]].map(([x, y], index) => {
    const [previousX, previousY] = stops[index]
    const handle = (x - previousX) * .55
    return 'C ' + (previousX + handle) + ' ' + previousY + ' ' + (x - handle) + ' ' + y + ' ' + x + ' ' + y
  })
  const entry = 'M -32 48 H 0 C ' + (firstX * .42) + ' 48 ' + (firstX * .55) + ' 25 ' + firstX + ' 25'

  return { width, height: 124, path: [entry, ...curves].join(' '), stops, finish }
}

function ScoreRoad({ variant, road }: { variant: 'wide' | 'compact'; road: typeof compactScoreRoad }) {
  const { width, height, path, stops, finish } = road
  return (
    <svg className={'detail-score-road detail-score-road--' + variant} viewBox={['0', '0', width, height].join(' ')} preserveAspectRatio="none" aria-hidden="true" focusable="false">
      <path className="detail-score-road-edge" d={path} />
      <path className="detail-score-road-surface" d={path} />
      <path className="detail-score-road-lane" d={path} />
      <g className="detail-score-road-stops">
        {stops.map(([x, y]) => <circle key={x} cx={x} cy={y} r={variant === 'wide' ? 8 : 6} />)}
      </g>
      <g className="detail-score-road-finish" transform={'translate(' + finish.x + ' ' + (finish.y - finish.poleHeight) + ')'}>
        <line x2="0" y2={finish.poleHeight} />
        <svg x="2" width={finish.size} height={finish.size} viewBox="0 0 48 48">
          <rect width="48" height="48" />
          <path d="M0 0h12v12H0z M24 0h12v12H24z M12 12h12v12H12z M36 12h12v12H36z M0 24h12v12H0z M24 24h12v12H24z M12 36h12v12H12z M36 36h12v12H36z" />
        </svg>
      </g>
    </svg>
  )
}

function scoreStopPosition(index: number, desktopRoad: typeof compactScoreRoad): CSSProperties {
  const variables: Record<string, string> = {}
  for (const [variant, road] of [['compact', compactScoreRoad], ['wide', desktopRoad]] as const) {
    const [x, y, clearance] = road.stops[index]
    variables['--stop-x-' + variant] = (100 * x / road.width) + '%'
    variables['--stop-y-' + variant] = (100 * (y + clearance) / road.height) + '%'
  }
  return variables
}

function textRight(element: Element) {
  const range = document.createRange()
  range.selectNodeContents(element)
  return range.getBoundingClientRect().right
}

function DetailScores({ place, infoRef }: { place: Place; infoRef: RefObject<HTMLDivElement | null> }) {
  const scoresRef = useRef<HTMLDivElement>(null)
  const [desktopRoad, setDesktopRoad] = useState<typeof compactScoreRoad | null>(null)

  useLayoutEffect(() => {
    const scores = scoresRef.current
    const info = infoRef.current
    const title = info?.querySelector('h1')
    if (!scores || !info || !title) return

    function measure() {
      if (!scores || !info || !title) return
      const finishSpace = parseFloat(getComputedStyle(scores).getPropertyValue('--finish-space'))
      if (!finishSpace) {
        setDesktopRoad(null)
        return
      }

      const infoLeft = info.getBoundingClientRect().left
      const supportingText = [...info.querySelectorAll('.category, .location, .dates dt, .dates dd, .card-reviewer-controls a')].map(textRight)
      const occupiedWidth = Math.ceil(Math.max(textRight(title), ...supportingText) - infoLeft)
      if (scores.style.getPropertyValue('--occupied-info-width') !== occupiedWidth + 'px') {
        scores.style.setProperty('--occupied-info-width', occupiedWidth + 'px')
      }
    }

    const observer = new ResizeObserver(measure)
    const roadObserver = new ResizeObserver(([entry]) => {
      const width = entry.contentRect.width
      const finishSpace = parseFloat(getComputedStyle(scores).getPropertyValue('--finish-space'))
      setDesktopRoad(previous => {
        if (!finishSpace) return null
        return previous?.width === width ? previous : desktopScoreRoad(width, finishSpace)
      })
    })
    roadObserver.observe(scores)
    observer.observe(info)
    observer.observe(title)
    document.fonts.addEventListener('loadingdone', measure)
    measure()
    return () => {
      observer.disconnect()
      roadObserver.disconnect()
      document.fonts.removeEventListener('loadingdone', measure)
    }
  }, [infoRef, place.name])

  return (
    <div className="detail-scores" ref={scoresRef}>
      <div className="detail-score-journey">
        <div className="detail-score-route">
          <dl className="detail-score-dimensions" aria-label="Tadimetre yolculuğu">
            {detailScoreLabels.map(([dimension, label], index) => {
              const value = place[dimension]
              return (
                <div key={dimension} style={scoreStopPosition(index, desktopRoad ?? compactScoreRoad)}>
                  <dt>{label}</dt>
                  <dd>{value == null ? <span aria-label="Puan girilmemiş">—</span> : <>{value.toFixed(1)}<small>{' / 5'}</small></>}</dd>
                </div>
              )
            })}
          </dl>
          {desktopRoad && <ScoreRoad variant="wide" road={desktopRoad} />}
          <ScoreRoad variant="compact" road={compactScoreRoad} />
        </div>
        <TadimetreScore value={place.rating ?? place.overall_rating} />
      </div>
    </div>
  )
}

export function DetailPage({ id, initial, search }: {
  id: number; initial?: VenuePage; search: string
}) {
  const infoRef = useRef<HTMLDivElement>(null)
  const [load] = useState(() => (signal: AbortSignal) => getVenuePage(id, signal))
  const { state, retry } = useRequest(load, true, initial)
  const evaluations = state.status === 'success' ? state.data.reviews : []
  const author = reviewAuthor(evaluations, id)
  useSeo(venuePageSeo(state.status === 'success' ? { status: 'success', data: state.data.place } : state, evaluations))
  const venueViewed = useRef(false)
  useEffect(() => {
    if (state.status !== 'success' || venueViewed.current) return
    venueViewed.current = true
    analytics.track('venue_view')
  }, [state.status])

  if (state.status === 'loading') {
    return <div className="detail-loading"><StatusPanel>Mekan yükleniyor…</StatusPanel></div>
  }
  if (state.status === 'error') {
    if (state.error instanceof ApiError && state.error.status === 404) return <NotFound />
    return (
      <StatusPanel error>
        <p>Mekan detayları yüklenemedi.</p>
        <button className="text-link" onClick={retry}>Tekrar dene</button>
      </StatusPanel>
    )
  }

  const place = state.data.place
  const siblings = evaluations.filter(item => item.detail_path !== '/mekanlar/' + id)
  return (
    <PlaceDetail
      reviewers={author}
      related={siblings.length > 0 && (
        <nav className="card-reviewer-controls" aria-label="Diğer değerlendirmeler">
          {siblings.map(({ detail_path, reviewer_label }, index) => (
            <Link key={detail_path} href={detail_path + search}>
              {reviewer_label?.trim() || 'Değerlendirme ' + (index + 1)}
            </Link>
          ))}
        </nav>
      )}
      place={{ ...place, district: displayLabel(place.district), city: displayLabel(place.city) }}
      infoRef={infoRef}
      rating={<DetailScores place={place} infoRef={infoRef} />}
      gallery={<PublicPhotoGallery photos={place.photos} name={place.name} />}
    />
  )
}

type DetailData = Pick<Place, 'category' | 'name' | 'district' | 'updated_at' | 'created_at' | 'photos' | 'short_review'> & {
  city: Place['city'] | null
  last_visit_date: Place['last_visit_date'] | null
}

export function PlaceDetail({ place, gallery, rating, titleAside, infoRef, reviewers, related }: {
  reviewers?: string
  related?: ReactNode
  place: DetailData
  gallery?: ReactNode
  rating?: ReactNode
  titleAside?: ReactNode
  infoRef?: RefObject<HTMLDivElement | null>
}) {
  return (
    <article className="detail">
      <header className="detail-header">
        <div className="detail-info" ref={infoRef}>
          <p className="category">{displayLabel(place.category)}</p>
          <div className="detail-title">
            <h1 id="page-title">{place.name}</h1>
            {titleAside}
          </div>
          <p className="location">{place.city === null ? place.district : `${place.district} / ${place.city}`}</p>
          <dl className="dates">
            {reviewers && <div className="reviewer-names">
              <dt>Değerlendiren</dt>
              <dd>{reviewers}</dd>
            </div>}
            {place.last_visit_date && <div>
              <dt>Son ziyaret</dt>
              <dd><VisitDate date={place.last_visit_date} /></dd>
            </div>}
            {place.updated_at !== place.created_at && (
              <div>
                <dt>Son güncelleme</dt>
                <dd><time dateTime={place.updated_at}>{updateDateFormat.format(new Date(place.updated_at))}</time></dd>
              </div>
            )}
          </dl>
          {related}
        </div>
        {rating}
      </header>
      {gallery ?? <PhotoGallery photos={place.photos} />}
      {place.short_review && (
        <section className="review" aria-labelledby="review-title">
          <h2 id="review-title">Kısa yorum</h2>
          <p>{place.short_review}</p>
        </section>
      )}
    </article>
  )
}

export function NotFound() {
  useSeo(missingSeo)
  return (
    <div className="status-panel">
      <h1 id="page-title">Mekan bulunamadı</h1>
      <p>Bu adres geçersiz olabilir veya mekan artık yayınlanmıyor olabilir.</p>
    </div>
  )
}
