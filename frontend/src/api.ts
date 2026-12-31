export type FocalPoint = { x: number; y: number; zoom?: number }

export interface Photo {
  id: number
  url: string | null
  caption: string | null
  focal_point?: FocalPoint | null
  thumbnail_urls?: Record<string, string> | null
}

export const scoreDimensions = ['taste_score', 'price_score', 'atmosphere_score', 'location_score'] as const
export type ScoreDimension = typeof scoreDimensions[number]
export const minimumScoreOptions = ['1', '1.5', '2', '2.5', '3', '3.5', '4', '4.5', '5']

export function scoreFilterKey(dimension: ScoreDimension): `min_${ScoreDimension}` {
  return `min_${dimension}`
}

export interface Place extends Record<ScoreDimension, number | null> {
  creator_label?: string | null
  id: number
  name: string
  city: string
  district: string
  address: string
  category: string
  overall_rating: number
  rating: number
  short_review: string | null
  pros: string | null
  cons: string | null
  last_visit_date: string
  created_at: string
  updated_at: string
  photos: Photo[]
}

export type PublishedEvaluation = Pick<Place, 'overall_rating' | 'short_review' | 'last_visit_date'> & {
  detail_path: string
  reviewer_label: string | null
  photos: Omit<Photo, 'id'>[]
}

export const filterLimits = { q: 200, city: 120, district: 120, category: 80 }
export type Filters = Partial<Record<keyof typeof filterLimits | ReturnType<typeof scoreFilterKey>, string>>

export interface VenuePage {
  place: Place
  reviews: PublishedEvaluation[]
}

export type CatalogueItem = Place & { reviews: PublishedEvaluation[] }
export interface PlacePage {
  items: CatalogueItem[]
  options: Pick<Place, 'city' | 'district' | 'category'>[]
  limit: number
  offset: number
}

export const maxApiInteger = 2_147_483_647
const placesUrl = '/api/v1/places'

export class RequestTimeoutError extends Error {
  constructor(message = 'Request timed out') {
    super(message)
    this.name = 'RequestTimeoutError'
  }
}

export class ApiError extends Error {
  readonly status: number
  readonly data?: unknown
  readonly retryAfter?: string | null

  constructor(status: number, data?: unknown, retryAfter?: string | null) {
    super(`HTTP ${status}`)
    this.status = status
    this.data = data
    this.retryAfter = retryAfter
  }
}

declare global {
  interface Window {
    tadimetreInitialRequest?: {
      url: string
      response: Promise<Response | undefined>
      abort?: () => void
    }
  }
}

function abortError(signal?: AbortSignal | null) {
  if (signal?.reason instanceof Error) return signal.reason
  if (typeof DOMException === 'function') return new DOMException('The operation was aborted.', 'AbortError')
  const error = new Error('The operation was aborted.')
  error.name = 'AbortError'
  return error
}

function awaitWithSignal<T>(
  promise: Promise<T>,
  signal?: AbortSignal | null,
  onAbort?: () => void,
): Promise<T> {
  if (!signal) return promise
  if (signal.aborted) {
    onAbort?.()
    return Promise.reject(abortError(signal))
  }
  return new Promise<T>((resolve, reject) => {
    const handleAbort = () => {
      onAbort?.()
      reject(abortError(signal))
    }
    signal.addEventListener('abort', handleAbort, { once: true })
    promise.then(
      (value) => {
        signal.removeEventListener('abort', handleAbort)
        resolve(value)
      },
      (error) => {
        signal.removeEventListener('abort', handleAbort)
        reject(error)
      },
    )
  })
}

export async function requestJson<T>(url: string, { headers, ...options }: RequestInit): Promise<T> {
  const requestHeaders = new Headers(headers)
  requestHeaders.set('Accept', 'application/json')
  const initial = typeof window !== 'undefined' ? window.tadimetreInitialRequest : undefined
  if (initial?.url === url) delete window.tadimetreInitialRequest
  const preloaded = initial?.url === url
    ? await awaitWithSignal(initial.response, options.signal, initial.abort)
    : undefined
  const abortBody = preloaded ? initial?.abort : undefined
  const response = preloaded || await fetch(url, { ...options, headers: requestHeaders })
  if (!response.ok) {
    const data: unknown = await awaitWithSignal(response.json().catch(() => undefined), options.signal, abortBody)
    throw new ApiError(response.status, data, response.headers.get('Retry-After'))
  }
  return awaitWithSignal(response.json(), options.signal, abortBody)
}

export function getPlaces(filters: Filters, limit: number, offset: number, signal: AbortSignal, origin = '') {
  const params = new URLSearchParams(filters)
  params.set('limit', String(limit))
  params.set('offset', String(offset))
  return requestJson<PlacePage>(origin + placesUrl + '/catalogue?' + params, { signal })
}

export function getVenuePage(id: number, signal: AbortSignal) {
  return requestJson<VenuePage>(placesUrl + '/' + id + '/page', { signal })
}

export function getPlace(id: number, signal: AbortSignal, origin = '') {
  return requestJson<Place>(origin + placesUrl + '/' + id, { signal })
}

export function getPlaceReviews(id: number, signal: AbortSignal, origin = '') {
  return requestJson<{ reviews: PublishedEvaluation[] }>(origin + placesUrl + '/' + id + '/reviews', { signal })
}

export function filterValueKey(value: string) {
  return value.toLowerCase().replace(/\u0307/g, '')
}

export function filterOptions(options: PlacePage['options']) {
  const cities = new Map<string, string>()
  const districts = new Map<string, Set<string>>()
  const categories = new Map<string, string>()
  for (const place of options) {
    const city = filterValueKey(place.city)
    if (!cities.has(city)) cities.set(city, place.city)
    const localDistricts = districts.get(city) ?? new Set<string>()
    localDistricts.add(place.district)
    districts.set(city, localDistricts)
    const key = filterValueKey(place.category)
    const previous = categories.get(key)
    if (previous === undefined || previous === previous.toLocaleLowerCase('tr-TR')) {
      categories.set(key, place.category)
    }
  }
  const sort = (values: Iterable<string>) => [...values].sort((a, b) => a.localeCompare(b, 'tr'))
  return { cities: sort(cities.values()), districts, categories: sort(categories.values()) }
}
