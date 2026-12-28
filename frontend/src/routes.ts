import { filterLimits, maxApiInteger, minimumScoreOptions, scoreDimensions, scoreFilterKey, type Filters } from './api'
import { isAdminPath, type AnalyticsPage } from './analytics'

export const pageSize = 12
const filterKeys = ['q', 'city', 'district', 'category'] as const

export function readFilters(params: URLSearchParams | FormData): Filters {
  const filters: Filters = {}
  for (const key of filterKeys) {
    const raw = params.get(key)
    if (typeof raw !== 'string') continue

    const value = Array.from(raw.trim()).slice(0, filterLimits[key]).join('')
    if (value) filters[key] = value
  }
  for (const dimension of scoreDimensions) {
    const key = scoreFilterKey(dimension)
    const value = params.get(key)
    if (typeof value === 'string' && minimumScoreOptions.includes(value)) filters[key] = value
  }
  return filters
}

export function listUrl(filters: Filters, offset = 0) {
  const params = new URLSearchParams(filters)
  if (offset > 0) params.set('offset', String(offset))
  return params.size ? `/?${params}` : '/'
}

export function catalogueRoute(search: string) {
  const params = new URLSearchParams(search)
  const filters = readFilters(params)
  const rawOffset = params.get('offset') ?? ''
  const offset = /^\d+$/.test(rawOffset) && Number(rawOffset) <= maxApiInteger ? Number(rawOffset) : 0
  return { filters, offset, resultsUrl: listUrl(filters, offset) }
}

export function routeFor(location: string) {
  const queryStart = location.indexOf('?')
  const pathname = queryStart === -1 ? location : location.slice(0, queryStart)
  const search = queryStart === -1 ? '' : location.slice(queryStart)
  const placeId = Number(/^\/mekanlar\/([1-9]\d*)\/?$/.exec(pathname)?.[1])
  const page: AnalyticsPage | null = isAdminPath(pathname) ? null
    : pathname === '/' ? 'home'
    : /^\/gizlilik\/?$/.test(pathname) ? 'privacy'
    : Number.isInteger(placeId) && placeId <= maxApiInteger ? 'venue' : 'not-found'
  return { pathname, search, placeId, page }
}
