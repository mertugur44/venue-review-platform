import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ApiError, filterLimits, filterValueKey, getFilterOptions, getPlace, getPlaces, maxApiInteger, type Filters, type Place } from './api'
import { displayLabel, PhotoGallery, PlaceCard, StatusPanel, TadimetreScore, VisitDate } from './components'
import { PublicPhotoGallery } from './public-photo-gallery'
import { Link, navigate } from './navigation'

const pageSize = 12
const filterKeys = ['q', 'district', 'category'] as const
const updateDateFormat = new Intl.DateTimeFormat('tr-TR', { dateStyle: 'long', timeZone: 'Europe/Istanbul' })

type RequestState<T> =
  | { status: 'loading' }
  | { status: 'success'; data: T }
  | { status: 'error'; error: unknown }

export function useRequest<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<RequestState<T>>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ status: 'success', data })
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setState({ status: 'error', error })
      },
    )
    return () => controller.abort()
  }, [load, attempt])

  function retry() {
    setState({ status: 'loading' })
    setAttempt((previous) => previous + 1)
  }

  return { state, retry }
}

function readFilters(params: URLSearchParams | FormData): Filters {
  const filters: Filters = {}
  for (const key of filterKeys) {
    const raw = params.get(key)
    if (typeof raw !== 'string') continue

    const value = Array.from(raw.trim()).slice(0, filterLimits[key]).join('')
    if (value) filters[key] = value
  }
  return filters
}

function listUrl(filters: Filters, offset = 0) {
  const params = new URLSearchParams(filters)
  if (offset > 0) params.set('offset', String(offset))
  return params.size ? `/?${params}` : '/'
}

function filterValues(values: string[], selected?: string) {
  if (!selected || values.includes(selected)) return values
  const key = filterValueKey(selected)
  const match = values.find((value) => filterValueKey(value) === key)
  return match ? values.map((value) => value === match ? selected : value) : [selected, ...values]
}

function FilterForm({ filters }: { filters: Filters }) {
  const { state, retry } = useRequest(getFilterOptions)
  const options = state.status === 'success' ? state.data : { districts: [], categories: [] }

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    navigate(listUrl(readFilters(new FormData(event.currentTarget))))
  }

  return (
    <form key={listUrl(filters)} className="filters" role="search" aria-label="Mekan filtreleri" onSubmit={applyFilters}>
      <div className="filter-fields ui-fields">
        <label>
          Mekan ara
          <input name="q" type="search" maxLength={filterLimits.q} defaultValue={filters.q} placeholder="Mekan adı veya anahtar kelime" />
        </label>
        <label>
          İlçe
          <select name="district" defaultValue={filters.district ?? ''} disabled={state.status !== 'success' && !filters.district}>
            <option value="">Tüm ilçeler</option>
            {filterValues(options.districts, filters.district).map((district) => (
              <option key={district} value={district}>{displayLabel(district)}</option>
            ))}
          </select>
        </label>
        <label>
          Kategori
          <select name="category" defaultValue={filters.category ?? ''} disabled={state.status !== 'success' && !filters.category}>
            <option value="">Tüm kategoriler</option>
            {filterValues(options.categories, filters.category).map((category) => (
              <option key={category} value={category}>{displayLabel(category)}</option>
            ))}
          </select>
        </label>
        <button className="ui-button ui-button--primary" type="submit">Ara</button>
      </div>
      {state.status === 'error' && (
        <p className="filter-feedback" role="status">
          İlçe ve kategori seçenekleri yüklenemedi. <button type="button" className="text-link" onClick={retry}>Tekrar dene</button>
        </p>
      )}
    </form>
  )
}

function PlaceResults({ filters, offset }: { filters: Filters; offset: number }) {
  const [load] = useState(() => (signal: AbortSignal) => getPlaces(filters, pageSize + 1, offset, signal))
  const { state, retry } = useRequest(load)

  if (state.status === 'loading') return <StatusPanel>Mekanlar yükleniyor…</StatusPanel>
  if (state.status === 'error') {
    return (
      <StatusPanel error>
        <p>Mekanlar yüklenemedi.</p>
        <button className="text-link" onClick={retry}>Tekrar dene</button>
      </StatusPanel>
    )
  }

  const items = state.data.items.slice(0, pageSize)
  const hasNext = state.data.items.length > pageSize && offset + pageSize <= maxApiInteger
  const from = listUrl(filters, offset).slice(1)

  return (
    <>
      {items.length ? (
        <div className="card-grid">
          {items.map((place) => <PlaceCard key={place.id} place={place} from={from} />)}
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

export function HomePage({ search }: { search: string }) {
  const params = new URLSearchParams(search)
  const filters = readFilters(params)
  const rawOffset = params.get('offset') ?? ''
  const offset = /^\d+$/.test(rawOffset) && Number(rawOffset) <= maxApiInteger ? Number(rawOffset) : 0
  const filterUrl = listUrl(filters)
  const resultsUrl = listUrl(filters, offset)
  const heading = useRef<HTMLHeadingElement>(null)
  const previousResultsUrl = useRef(resultsUrl)

  useEffect(() => { document.title = 'Tadimetre' }, [])
  useEffect(() => {
    if (previousResultsUrl.current === resultsUrl) return

    previousResultsUrl.current = resultsUrl
    heading.current?.focus()
  }, [resultsUrl])

  return (
    <>
      <section className="intro" aria-labelledby="page-title">
        <h1 id="page-title">Mekanları keşfet</h1>
        <p>Fotoğraflara, ziyaret notlarına ve mekan puanlarına göz at.</p>
        <FilterForm filters={filters} />
      </section>
      <section className="results" aria-labelledby="results-title">
        <div className="section-heading">
          <h2 id="results-title" ref={heading} tabIndex={-1}>Mekanlar</h2>
          {filterUrl !== '/' && <Link className="text-link" href="/">Filtreleri temizle</Link>}
        </div>
        <PlaceResults key={resultsUrl} filters={filters} offset={offset} />
      </section>
    </>
  )
}

export function DetailPage({ id }: { id: number }) {
  const [load] = useState(() => (signal: AbortSignal) => getPlace(id, signal))
  const { state, retry } = useRequest(load)
  const name = state.status === 'success' ? state.data.name : 'Mekan detayı'

  useEffect(() => { document.title = `${name} · Tadimetre` }, [name])

  if (state.status === 'loading') return <StatusPanel>Mekan yükleniyor…</StatusPanel>
  if (state.status === 'error') {
    if (state.error instanceof ApiError && state.error.status === 404) return <NotFound />
    return (
      <StatusPanel error>
        <p>Mekan detayları yüklenemedi.</p>
        <button className="text-link" onClick={retry}>Tekrar dene</button>
      </StatusPanel>
    )
  }

  const place = state.data
  return (
    <PlaceDetail
      place={place}
      rating={<TadimetreScore value={place.overall_rating} />}
      gallery={<PublicPhotoGallery photos={place.photos} />}
    />
  )
}

type DetailData = Pick<Place, 'category' | 'name' | 'district' | 'updated_at' | 'created_at' | 'photos' | 'short_review'> & {
  city: Place['city'] | null
  last_visit_date: Place['last_visit_date'] | null
}

export function PlaceDetail({ place, gallery, rating, titleAside }: {
  place: DetailData
  gallery?: ReactNode
  rating?: ReactNode
  titleAside?: ReactNode
}) {
  return (
    <article className="detail">
      <header className="detail-header">
        <div className="detail-info">
          <p className="category">{displayLabel(place.category)}</p>
          <div className="detail-title">
            <h1 id="page-title">{place.name}</h1>
            {titleAside}
          </div>
          <p className="location">{place.city === null ? place.district : `${place.district} / ${place.city}`}</p>
          <dl className="dates">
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
  return (
    <div className="status-panel">
      <h1 id="page-title">Mekan bulunamadı</h1>
      <p>Bu adres geçersiz olabilir veya mekan artık yayınlanmıyor olabilir.</p>
    </div>
  )
}
