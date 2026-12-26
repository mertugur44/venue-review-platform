export type FocalPoint = { x: number; y: number; zoom?: number }

export interface Photo {
  id: number
  url: string | null
  caption: string | null
  focal_point?: FocalPoint | null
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

interface PlacePage {
  items: Place[]
  limit: number
  offset: number
}

export const maxApiInteger = 2_147_483_647
const placesUrl = '/api/v1/places'

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly data?: unknown,
    public readonly retryAfter?: string | null,
  ) {
    super(`HTTP ${status}`)
  }
}

export async function requestJson<T>(url: string, { headers, ...options }: RequestInit): Promise<T> {
  const requestHeaders = new Headers(headers)
  requestHeaders.set('Accept', 'application/json')
  const response = await fetch(url, { ...options, headers: requestHeaders })
  if (!response.ok) {
    const data: unknown = await response.json().catch(() => undefined)
    throw new ApiError(response.status, data, response.headers.get('Retry-After'))
  }
  return response.json()
}

function getPlacePage(params: URLSearchParams, limit: number, offset: number, signal: AbortSignal) {
  const page = new URLSearchParams(params)
  page.set('limit', String(limit))
  page.set('offset', String(offset))
  return requestJson<PlacePage>(`${placesUrl}?${page}`, { signal })
}

export async function getPlaces(filters: Filters, limit: number, offset: number, signal: AbortSignal): Promise<PlacePage> {
  const params = new URLSearchParams(filters)
  params.delete('city')
  const minimums = scoreDimensions.flatMap((dimension) => {
    const key = scoreFilterKey(dimension)
    const value = params.get(key)
    params.delete(key)
    return value === null ? [] : [{ dimension, minimum: Number(value) }]
  })

  if (!filters.city && !minimums.length) return getPlacePage(params, limit, offset, signal)

  // Apply city and score constraints to upstream matches before counting them for pagination.
  const items: Place[] = []
  let matched = 0
  let upstreamOffset = 0
  while (upstreamOffset <= maxApiInteger && items.length < limit) {
    const page = await getPlacePage(params, 100, upstreamOffset, signal)
    for (const place of page.items) {
      if (filters.city && filterValueKey(place.city) !== filterValueKey(filters.city)) continue
      if (!minimums.every(({ dimension, minimum }) => {
        const score = place[dimension]
        return score != null && score >= minimum
      })) continue
      if (matched++ >= offset) items.push(place)
      if (items.length === limit) break
    }
    if (page.items.length < page.limit) break
    upstreamOffset += page.limit
  }
  return { items, limit, offset }
}

export function getPlace(id: number, signal: AbortSignal) {
  return requestJson<Place>(`${placesUrl}/${id}`, { signal })
}

export function getPlaceReviews(id: number, signal: AbortSignal) {
  return requestJson<{ reviews: PublishedEvaluation[] }>(`${placesUrl}/${id}/reviews`, { signal })
}

export function filterValueKey(value: string) {
  return value.toLowerCase().replace(/\u0307/g, '')
}

export async function getFilterOptions(signal: AbortSignal) {
  const cities = new Map<string, string>()
  const districts = new Map<string, Set<string>>()
  const categories = new Map<string, string>()
  let offset = 0

  while (offset <= maxApiInteger) {
    const page = await getPlaces({}, 100, offset, signal)
    for (const place of page.items) {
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
    if (page.items.length < page.limit) break
    offset += page.limit
  }

  const sort = (values: Iterable<string>) => [...values].sort((a, b) => a.localeCompare(b, 'tr'))
  return { cities: sort(cities.values()), districts, categories: sort(categories.values()) }
}
