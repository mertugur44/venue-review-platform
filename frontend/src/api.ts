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
  constructor(public readonly status: number) {
    super(`HTTP ${status}`)
  }
}

async function get<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal, headers: { Accept: 'application/json' } })
  if (!response.ok) throw new ApiError(response.status)
  return response.json()
}

export function getPlaces(filters: Filters, limit: number, offset: number, signal: AbortSignal) {
  const params = new URLSearchParams(filters)
  params.set('limit', String(limit))
  params.set('offset', String(offset))
  return get<PlacePage>(`${placesUrl}?${params}`, signal)
}

export function getPlace(id: number, signal: AbortSignal) {
  return get<Place>(`${placesUrl}/${id}`, signal)
}

export async function getFilterOptions(signal: AbortSignal) {
  const districts = new Set<string>()
  const categories = new Set<string>()
  let offset = 0

  while (offset <= maxApiInteger) {
    const page = await getPlaces({}, 100, offset, signal)
    for (const place of page.items) {
      districts.add(place.district)
      categories.add(place.category)
    }
    if (page.items.length < page.limit) break
    offset += page.limit
  }

  const sort = (values: Set<string>) => [...values].sort((a, b) => a.localeCompare(b, 'tr'))
  return { districts: sort(districts), categories: sort(categories) }
}
