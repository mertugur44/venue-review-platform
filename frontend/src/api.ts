export interface Photo {
  id: number
  url: string | null
  caption: string | null
}

export interface Place {
  id: number
  name: string
  city: string
  district: string
  address: string
  category: string
  overall_rating: number
  short_review: string | null
  pros: string | null
  cons: string | null
  last_visit_date: string
  created_at: string
  updated_at: string
  photos: Photo[]
}

export const filterLimits = { q: 200, district: 120, category: 80 }
export type Filters = Partial<Record<keyof typeof filterLimits, string>>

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

export function getPlaces(filters: Filters, limit: number, offset: number, signal: AbortSignal) {
  const params = new URLSearchParams(filters)
  params.set('limit', String(limit))
  params.set('offset', String(offset))
  return requestJson<PlacePage>(`${placesUrl}?${params}`, { signal })
}

export function getPlace(id: number, signal: AbortSignal) {
  return requestJson<Place>(`${placesUrl}/${id}`, { signal })
}

export function filterValueKey(value: string) {
  return value.toLowerCase().replace(/\u0307/g, '')
}

export async function getFilterOptions(signal: AbortSignal) {
  const districts = new Set<string>()
  const categories = new Map<string, string>()
  let offset = 0

  while (offset <= maxApiInteger) {
    const page = await getPlaces({}, 100, offset, signal)
    for (const place of page.items) {
      districts.add(place.district)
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
  return { districts: sort(districts), categories: sort(categories.values()) }
}
