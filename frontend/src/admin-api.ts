import { ApiError, type FocalPoint, type Place, type ScoreDimension } from './api'

export interface EditorAccount {
  id: number
  display_name: string
  email: string
  is_active: boolean
  created_at: string
}

export type PlaceStatus = 'draft' | 'pending_review' | 'published'
export type ReviewAction = 'submit' | 'approve' | 'reject'
export type VenueAccess = { role: 'admin'; categories: string[] } | { role: 'editor' }
type LegacyFields = 'city' | 'address' | 'overall_rating' | 'rating' | 'last_visit_date'

export type AdminPlace = Omit<Place, LegacyFields> & {
  [Key in LegacyFields]: Place[Key] | null
} & {
  status: PlaceStatus
  created_by: number | null
  updated_by: number | null
  created_by_display_name?: string | null
  updated_by_display_name?: string | null
}

export interface VenueIdentity {
  name: string
  city: string
  district: string
  address: string
  category: string
}

export type VenueCandidate = Omit<VenueIdentity, 'city' | 'address'> & {
  venue_id: number
  city: string | null
  address: string | null
}

export interface EvaluationFields extends Partial<Record<ScoreDimension, number>> {
  last_visit_date: string
  short_review: string | null
  status?: 'draft' | 'published'
}

type PlaceFields = EvaluationFields & Omit<VenueIdentity, 'category'> & { category?: string }


type PhotoSelection = ({ photo_id: number } | { upload_index: number }) & { focal_point?: FocalPoint | null; caption?: string | null }
const adminUrl = '/api/v1/admin'
export const sessionExpiredEvent = 'admin-session-expired'
export const adminPageSize = 20

class AdminApiError extends ApiError {
  constructor(status: number, public readonly detail: unknown) {
    super(status)
  }
}

const formLabels: Record<string, string> = {
  name: 'Mekan adı', city: 'Şehir', district: 'İlçe', address: 'Açık adres',
  category: 'Kategori', overall_rating: 'Genel puan', last_visit_date: 'Son ziyaret tarihi',
  taste_score: 'Lezzet', price_score: 'Fiyat', atmosphere_score: 'Ortam', location_score: 'Konum',
  short_review: 'Kısa yorum', status: 'Yayın durumu', photos: 'Fotoğraflar',
}

export function isExistingReviewConflict(error: unknown) {
  return error instanceof AdminApiError && error.status === 409 && error.detail === 'You already reviewed this venue'
}

export function adminError(error: unknown, fallback: string) {
  if (error instanceof AdminApiError && error.status === 409 &&
    error.detail === 'Shared venue identity cannot be changed through an evaluation') {
    return 'Bu mekanın kimlik bilgileri birden fazla değerlendirmede kullanılıyor. Mekan bilgilerini değiştirmeden kaydedin.'
  }
  if (error instanceof ApiError) {
    if (error.status === 409) return 'Bu kayıt başka bir yerde değiştirildi. Güncel sürümü açmak için sayfayı yenileyin.'
    if (error.status === 428) return 'Düzenlemeye devam etmek için sayfayı yenileyin.'
    if (error.status === 429) return 'Çok fazla giriş denemesi yapıldı. Birkaç dakika sonra tekrar deneyin.'
    if (error.status === 413) return 'Fotoğraf veya toplam yükleme boyutu sınırı aşıldı.'
    if (error.status === 404) return 'Mekan bulunamadı veya silinmiş.'
  }
  if (error instanceof AdminApiError && error.status === 422) {
    if (Array.isArray(error.detail)) {
      const fields = new Set(error.detail.flatMap((item: unknown) => {
        if (item === null || typeof item !== 'object' || !('loc' in item) || !Array.isArray(item.loc)) return []
        return item.loc
          .filter((key): key is string => typeof key === 'string' && Object.hasOwn(formLabels, key))
          .map((key) => formLabels[key])
      }))
      if (fields.size) return `Şu alanları kontrol edin: ${[...fields].join(', ')}.`
    }
    if (error.detail === 'Use a valid JPEG, PNG or WebP photo' || error.detail === 'Animated photos are unsupported') {
      return 'Geçerli, hareketsiz bir JPEG, PNG veya WebP dosyası seçin.'
    }
    if (error.detail === 'Invalid existing photo selection') {
      return 'Galeri değişmiş. Sayfayı yenileyip fotoğrafları tekrar düzenleyin.'
    }
  }
  return fallback
}

async function adminRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (options.method && options.method !== 'GET') headers.set('X-Admin-Request', '1')
  if (typeof options.body === 'string') headers.set('Content-Type', 'application/json')
  const response = await fetch(adminUrl + path, { ...options, headers, cache: 'no-store' })
  if (!response.ok) {
    if (response.status === 401 && path !== '/login' && path !== '/session') {
      window.dispatchEvent(new Event(sessionExpiredEvent))
    }
    const body = await response.json().catch(() => null)
    throw new AdminApiError(response.status, body?.detail)
  }
  return response.status === 204 ? undefined as T : response.json()
}

export const checkAdminSession = (signal: AbortSignal) => adminRequest<void>('/session', { signal })
export const loginAdmin = (username: string, password: string) =>
  adminRequest<void>('/login', { method: 'POST', body: JSON.stringify({ username, password }) })
export const logoutAdmin = () => adminRequest<void>('/logout', { method: 'POST' })
export const getAdminEditors = (signal: AbortSignal) => adminRequest<EditorAccount[]>('/editors', { signal })
export const createAdminEditor = (display_name: string, email: string, password: string) =>
  adminRequest<EditorAccount>('/editors', { method: 'POST', body: JSON.stringify({ display_name, email, password }) })
export const setAdminEditorStatus = (id: number, is_active: boolean) =>
  adminRequest<EditorAccount>('/editors/' + id, { method: 'PATCH', body: JSON.stringify({ is_active }) })
export const getAdminPlace = (id: number, signal: AbortSignal) =>
  adminRequest<AdminPlace>(`/places/${id}`, { signal })
export const getAdminPlaces = (offset: number, signal: AbortSignal) =>
  adminRequest<{ items: AdminPlace[] }>(`/places?limit=${adminPageSize + 1}&offset=${offset}`, { signal })
export async function getVenueAccess(signal: AbortSignal): Promise<VenueAccess> {
  await checkAdminSession(signal)
  // The session response has no role. The category catalog is admin-only.
  try {
    const categories = await adminRequest<string[]>('/places/categories', { signal })
    return { role: 'admin', categories }
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return { role: 'editor' }
    throw error
  }
}

export const reviewAdminPlace = (place: AdminPlace, action: ReviewAction) =>
  adminRequest<AdminPlace>('/places/' + place.id + '/' + action, {
    method: 'POST',
    headers: { 'X-Place-Version': place.updated_at },
  })
export const deleteAdminPlace = (id: number) =>
  adminRequest<void>(`/places/${id}`, { method: 'DELETE' })

export const findVenueCandidates = (identity: VenueIdentity) =>
  adminRequest<VenueCandidate[]>('/places/venue-candidates', { method: 'POST', body: JSON.stringify(identity) })

export function saveAdminPlace(
  place: Pick<AdminPlace, 'id' | 'updated_at'> | undefined,
  fields: PlaceFields, photos: PhotoSelection[], files: File[],
) {
  const path = place ? `/places/${place.id}` : '/places'
  return writeEvaluation(path, fields, photos, files, place?.updated_at)
}

export function attachVenueReview(venueId: number, evaluation: EvaluationFields, photos: PhotoSelection[], files: File[]) {
  return writeEvaluation('/places/venues/' + venueId + '/reviews', evaluation, photos, files)
}

function writeEvaluation(
  path: string, fields: EvaluationFields, photos: PhotoSelection[], files: File[], version?: string,
) {
  const payload = JSON.stringify({ ...fields, photos })
  let body: string | FormData = payload
  if (files.length) {
    path += '/editor'
    const form = new FormData()
    form.append('place', payload)
    for (const file of files) form.append('files', file)
    body = form
  }
  return adminRequest<AdminPlace>(path, {
    method: version ? 'PATCH' : 'POST',
    headers: version ? { 'X-Place-Version': version } : undefined,
    body,
  })
}
