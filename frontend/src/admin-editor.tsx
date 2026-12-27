import { useEffect, useLayoutEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import {
  adminError, attachVenueReview, findVenueCandidates, isExistingReviewConflict, saveAdminPlace,
  type AdminPlace, type EvaluationFields, type VenueAccess, type VenueCandidate, type VenueIdentity,
} from './admin-api'
import { ApiError } from './api'
import { PhotoFraming } from './admin-cover-framing'
import { VisitDateField } from './admin-visit-date'
import type { FocalPoint, Photo, ScoreDimension } from './api'
import { PhotoFrame, TadimetreScore } from './components'
import { Link, navigate } from './navigation'

type CandidateLookup = {
  key: string
  candidates: VenueCandidate[]
  choice?: number | 'new'
  conflicts: number[]
}

type GalleryEntry = ({ photo: Photo } | { file: File; id: number }) & { focalPoint?: FocalPoint | null; caption?: string }
const scores = Array.from({ length: 9 }, (_, index) => 1 + index * 0.5)
const scoreFields = [
  ['taste_score', 'Lezzet', 'Yemek ve içecek kalitesi'],
  ['price_score', 'Fiyat', 'Fiyat-performans ve uygunluk. 1 çok pahalı, 5 çok uygun.'],
  ['atmosphere_score', 'Ortam', 'Temizlik, rahatlık ve ambiyans'],
  ['location_score', 'Konum', 'Ulaşım, erişilebilirlik ve çevre avantajı'],
] as const satisfies readonly (readonly [ScoreDimension, string, string])[]
const categoryPrefix = 'category:'
const newCategoryOption = 'new'
const maxPhotos = 30
const megabyte = 1024 ** 2
const supportedTypes = ['image/jpeg', 'image/png', 'image/webp']
const scoreLabel = (score: number) => `${score.toFixed(1).replace('.', ',')} / 5`

function GalleryPhoto({ entry, label, disabled, onChange }: {
  entry: GalleryEntry
  label: string
  disabled: boolean
  onChange: (point: FocalPoint | null) => void
}) {
  const file = 'file' in entry ? entry.file : undefined
  const [url, setUrl] = useState<string>()
  useEffect(() => {
    if (!file) return
    const objectUrl = URL.createObjectURL(file)
    setUrl(objectUrl)
    return () => URL.revokeObjectURL(objectUrl)
  }, [file])
  const photo: Photo = 'photo' in entry ? entry.photo : { id: 0, url: url ?? null, caption: null }
  const point = entry.focalPoint === undefined ? photo.focal_point : entry.focalPoint
  if (photo.url) {
    return <PhotoFraming photo={{ ...photo, focal_point: point }} label={label} disabled={disabled} onChange={onChange} />
  }
  return <PhotoFrame photo={photo} />
}

export function AdminEditor({ place, access, allowPublication = true }: {
  place?: AdminPlace
  access: VenueAccess
  allowPublication?: boolean
}) {
  const canSetStatus = access.role === 'admin' && allowPublication && place?.status !== 'pending_review'
  const [gallery, setGallery] = useState<GalleryEntry[]>(() => place?.photos.map((photo) => ({ photo })) ?? [])
  const [dimensions, setDimensions] = useState<Partial<Record<ScoreDimension, number>>>(() => ({
    taste_score: place?.taste_score ?? undefined,
    price_score: place?.price_score ?? undefined,
    atmosphere_score: place?.atmosphere_score ?? undefined,
    location_score: place?.location_score ?? undefined,
  }))
  const selectedScores = Object.values(dimensions).filter((value) => value !== undefined)
  const completeScores = selectedScores.length === scoreFields.length
  const savedRating = place?.overall_rating ?? null
  const requireScores = savedRating === null || selectedScores.length > 0
  const previewRating = completeScores
    ? Math.round(selectedScores.reduce((sum, score) => sum + score, 0) / scoreFields.length * 2) / 2
    : selectedScores.length === 0 ? savedRating : null
  const categories = access.role === 'admin' ? access.categories : []
  const [categoryChoice, setCategoryChoice] = useState(place ? categoryPrefix + place.category : '')
  const addingCategory = categoryChoice === newCategoryOption
  const [pending, setPending] = useState<'checking' | 'saving' | null>(null)
  const busy = pending !== null
  const [lookup, setLookup] = useState<CandidateLookup>()
  const [lookupError, setLookupError] = useState('')
  const candidatePanel = useRef<HTMLElement>(null)
  const candidates = lookup?.candidates
  const [error, setError] = useState('')
  const [photoError, setPhotoError] = useState('')
  const photoId = useRef(0)
  const pendingFocus = useRef<{ item: HTMLLIElement; direction: -1 | 1 }>(null)
  const coverIndex = gallery.findIndex((entry) => 'file' in entry || entry.photo.url)

  useLayoutEffect(() => {
    const moved = pendingFocus.current
    if (!moved) return
    pendingFocus.current = null
    const control = moved.item.querySelector<HTMLButtonElement>(`[data-photo-move="${moved.direction}"]:enabled`)
      ?? moved.item.querySelector<HTMLButtonElement>('[data-photo-move]:enabled')
    control?.focus()
  }, [gallery])

  useLayoutEffect(() => {
    if (candidates || lookupError) candidatePanel.current?.focus()
  }, [candidates, lookupError])

  function resetLookup() {
    if (place) return
    setLookup(undefined)
    setLookupError('')
  }

  function readIdentity(fields: FormData): VenueIdentity {
    const value = (name: string) => String(fields.get(name) ?? '').trim()
    const category = access.role === 'editor' ? value('category')
      : addingCategory ? value('new_category') : categoryChoice.slice(categoryPrefix.length)
    return { name: value('name'), city: value('city'), district: value('district'), address: value('address'), category }
  }

  async function checkVenue(identity: VenueIdentity) {
    setLookupError('')
    setLookup(undefined)
    if (Object.values(identity).some((value) => !value)) {
      setLookupError('Kontrol etmek için mekan adı, şehir, ilçe, adres ve kategori bilgilerini girin.')
      return
    }
    setPending('checking')
    try {
      const matches = await findVenueCandidates(identity)
      const result: CandidateLookup = {
        key: JSON.stringify(identity), candidates: matches, choice: matches.length ? undefined : 'new', conflicts: [],
      }
      setLookup(result)
      return result
    } catch (failure) {
      setLookupError(adminError(failure, 'Kayıtlı mekanlar kontrol edilemedi. Tekrar deneyin.'))
    } finally {
      setPending(null)
    }
  }

  function addPhotos(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.currentTarget.files ?? [])
    event.currentTarget.value = ''
    if (!files.length) return
    if (gallery.length + files.length > maxPhotos) {
      setPhotoError('Galeriye en fazla 30 fotoğraf ekleyebilirsiniz.')
      return
    }
    if (files.some((file) => file.type && !supportedTypes.includes(file.type))) {
      setPhotoError('JPEG, PNG veya WebP dosyası seçin.')
      return
    }
    if (files.some((file) => file.size > 8 * megabyte)) {
      setPhotoError('Her fotoğraf en fazla 8 MB olabilir.')
      return
    }
    const queuedBytes = gallery.reduce((sum, item) => sum + ('file' in item ? item.file.size : 0), 0)
    if (files.reduce((sum, file) => sum + file.size, queuedBytes) > 47 * megabyte) {
      setPhotoError('Tek kayıtta en fazla 47 MB yeni fotoğraf ekleyebilirsiniz.')
      return
    }
    setPhotoError('')
    const entries = files.map((file) => ({ file, id: photoId.current++ }))
    setGallery((current) => [...current, ...entries])
  }

  function move(index: number, direction: -1 | 1, button: HTMLButtonElement) {
    const next = [...gallery]
    const target = index + direction
    next[index] = gallery[target]
    next[target] = gallery[index]
    const item = button.closest('li')
    if (item) pendingFocus.current = { item, direction }
    setGallery(next)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const fields = new FormData(event.currentTarget)
    const identity = readIdentity(fields)
    if (!identity.category.trim()) {
      setError('Bir kategori seçin veya yeni kategori adını yazın.')
      return
    }
    if (requireScores && !completeScores) {
      setError('Tadimetre puanı için dört alt puanı da seçin.')
      return
    }
    setError('')
    let venueId: number | undefined
    if (!place) {
      const result = lookup?.key === JSON.stringify(identity) ? lookup : await checkVenue(identity)
      if (result?.choice === undefined) return
      if (typeof result.choice === 'number') venueId = result.choice
    }
    const files: File[] = []
    const photos = gallery.map((entry) => {
      const metadata = {
        focal_point: entry.focalPoint,
        caption: entry.caption === undefined ? undefined : entry.caption.trim() || null,
      }
      if ('photo' in entry) return { photo_id: entry.photo.id, ...metadata }
      const upload_index = files.length
      files.push(entry.file)
      return { upload_index, ...metadata }
    })
    const selectedStatus = fields.get('status') === 'published' ? 'published' : 'draft'
    const status = canSetStatus && selectedStatus !== place?.status ? selectedStatus
      : access.role === 'editor' && !place ? 'draft' : undefined
    const evaluation: EvaluationFields = {
      ...dimensions, last_visit_date: String(fields.get('last_visit_date') ?? ''),
      short_review: String(fields.get('short_review') ?? '').trim() || null, status,
    }
    setPending('saving')
    try {
      if (venueId === undefined) {
        await saveAdminPlace(place, {
          ...evaluation, ...identity,
          category: addingCategory || identity.category !== place?.category ? identity.category : undefined,
        }, photos, files)
      } else {
        await attachVenueReview(venueId, evaluation, photos, files)
      }
      navigate('/admin/places')
    } catch (failure) {
      if (venueId !== undefined && isExistingReviewConflict(failure)) {
        const conflictId = venueId
        setLookup((current) => current && { ...current, choice: undefined, conflicts: [...current.conflicts, conflictId] })
        candidatePanel.current?.focus()
      } else {
        setError(venueId !== undefined && access.role === 'admin' && failure instanceof ApiError && failure.status === 403
          ? 'Kayıtlı bir mekana değerlendirme eklemek için bir kullanıcı hesabıyla giriş yapın.'
          : adminError(failure, 'Kaydedilemedi. Bilgileri kontrol edip tekrar deneyin.'))
      }
    } finally {
      setPending(null)
    }
  }

  return (
    <div className="admin-editor">
      <Link className="ui-button ui-button--compact admin-editor-back" href="/admin/places">← Mekanlara dön</Link>
      <div className="admin-heading">
        <h1>{place ? 'Mekanı düzenle' : 'Yeni mekan ekle'}</h1>
        {place && <Link className="ui-button ui-button--secondary" href={`/admin/places/${place.id}/preview`}>Önizle</Link>}
      </div>
      <form className="admin-stack ui-fields" onSubmit={submit}>
        <fieldset className="admin-panel admin-fields" aria-labelledby="admin-place-fields" disabled={busy}>
          <h2 className="admin-full" id="admin-place-fields">Mekan bilgileri</h2>
          <label className="admin-full">Mekan adı<input name="name" maxLength={200} defaultValue={place?.name} onChange={resetLookup} required /></label>
          <label>Şehir<input name="city" maxLength={120} defaultValue={place?.city ?? ''} onChange={resetLookup} required /></label>
          <label>İlçe<input name="district" maxLength={120} defaultValue={place?.district} onChange={resetLookup} required /></label>
          <label className="admin-full">Açık adres<input name="address" maxLength={500} defaultValue={place?.address ?? ''} onChange={resetLookup} required /></label>
          {access.role === 'editor' ? (
            <label>Kategori<input name="category" maxLength={80} defaultValue={place?.category} onChange={resetLookup} required /></label>
          ) : <div className="admin-field">
            <label htmlFor="admin-category">Kategori</label>
            <select
              id="admin-category"
              value={categoryChoice}
              onChange={(event) => {
                setCategoryChoice(event.currentTarget.value)
                resetLookup()
              }}
              required
            >
              <option value="" disabled>Kategori seçin</option>
              {place && !categories.includes(place.category) && (
                <option value={categoryPrefix + place.category}>{place.category} (mevcut)</option>
              )}
              {categories.map((name) => <option key={name} value={categoryPrefix + name}>{name}</option>)}
              <option value={newCategoryOption}>+ Yeni kategori ekle</option>
            </select>

            {addingCategory && (
              <label>Yeni kategori adı
                <input name="new_category" maxLength={80} onChange={resetLookup} required />
                <span className="admin-help">Eşleşen bir ad varsa mevcut kategori kullanılır.</span>
              </label>
            )}
          </div>}
          {!place && (
            <section className="admin-venue-lookup admin-full admin-stack" aria-label="Kayıtlı mekan kontrolü"
              ref={candidatePanel} tabIndex={-1}>
              {!lookup && <button className="ui-button ui-button--secondary" type="button" disabled={busy}
                onClick={(event) => {
                  if (event.currentTarget.form) void checkVenue(readIdentity(new FormData(event.currentTarget.form)))
                }}>
                Kayıtlı mekanları kontrol et
              </button>}
              {pending === 'checking' && <p className="admin-help" role="status">Kayıtlı mekanlar kontrol ediliyor…</p>}
              {lookupError && <p className="admin-error" role="alert">{lookupError}</p>}
              {lookup && !lookup.candidates.length && <p className="admin-help" role="status">Eşleşen mekan bulunamadı.</p>}
              {lookup && lookup.candidates.length > 0 && (
                <>
                  <p><strong>Bu yer zaten kayıtlı olabilir.</strong> Aynı şube ise kayıtlı mekanı seçin.</p>
                  <ul className="admin-venue-candidates">
                    {lookup.candidates.map((candidate) => {
                      const selected = lookup.choice === candidate.venue_id
                      const conflict = lookup.conflicts.includes(candidate.venue_id)
                      return (
                        <li key={candidate.venue_id}>
                          <div>
                            <strong>{candidate.name}</strong>
                            <p>{[candidate.district, candidate.city, candidate.category].filter(Boolean).join(' · ')}</p>
                            {candidate.address && <p>{candidate.address}</p>}
                            {conflict && <p className="admin-error" role="alert">Bu mekan için zaten bir değerlendirmeniz var.</p>}
                          </div>
                          <button className="ui-button ui-button--secondary" type="button" aria-pressed={selected}
                            disabled={conflict} onClick={() => setLookup({ ...lookup, choice: candidate.venue_id })}>
                            {selected ? 'Bu mekan seçildi' : 'Bu yere değerlendirme ekle'}
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                  {!lookup.conflicts.length ? <button className="ui-button ui-button--secondary" type="button"
                    aria-pressed={lookup.choice === 'new'} onClick={() => setLookup({ ...lookup, choice: 'new' })}>
                    {lookup.choice === 'new' ? 'Farklı yer seçildi' : 'Farklı bir yer olarak devam et'}
                  </button> : <p className="admin-help">Başka bir şubeyi kastediyorsanız mekan bilgilerini güncelleyin.</p>}
                </>
              )}
            </section>
          )}
          <VisitDateField initial={place?.last_visit_date} />

          {canSetStatus ? (
            <div className="admin-field">
              <label htmlFor="admin-publication">Yayın durumu</label>
              <select id="admin-publication" name="status" defaultValue={place?.status ?? 'draft'}>
                <option value="draft">Taslak</option>
                <option value="published">Yayında</option>
              </select>
            </div>
          ) : (
            <p className="admin-help admin-full">
              {place?.status === 'pending_review' ? 'İncelemede. Yayın durumu mekan listesindeki inceleme işlemlerinden değiştirilebilir.'
                : access.role === 'editor' ? 'Taslak olarak kaydedilir. İncelemeye mekan listesinden gönderebilirsiniz.'
                  : 'Taslak. Yayınlamak için editörün incelemeye göndermesi gerekir.'}
            </p>
          )}
          <div className="admin-full admin-field">
            <label htmlFor="admin-review">Kısa yorum</label>
            <textarea id="admin-review" name="short_review" rows={4} maxLength={2000} defaultValue={place?.short_review ?? ''} />
          </div>
        </fieldset>
        <fieldset className="admin-panel admin-fields" aria-labelledby="admin-score-fields" disabled={busy}>
          <h2 className="admin-full" id="admin-score-fields">Puanlama</h2>
          {scoreFields.map(([field, label, description]) => (
            <div className="admin-field" key={field}>
              <label htmlFor={field}>{label}</label>
              <select
                id={field}
                name={field}
                aria-describedby={field + '-help'}
                required={requireScores}
                value={dimensions[field] ?? ''}
                onChange={(event) => {
                  const value = event.currentTarget.value
                  setDimensions((current) => ({ ...current, [field]: value ? Number(value) : undefined }))
                }}
              >
                <option value="" disabled={!place || place.taste_score !== null}>Puan seçin</option>
                {scores.map((score) => <option key={score} value={score}>{scoreLabel(score)}</option>)}
              </select>
              <p className="admin-help" id={field + '-help'}>{description}</p>
            </div>
          ))}
          <output className="admin-full admin-rating-field" aria-label="Hesaplanan Tadimetre puanı">
            {previewRating === null
              ? <span className="admin-help">Hesaplamak için dört alt puanı da seçin.</span>
              : <TadimetreScore value={previewRating} />}
            {!requireScores && <span className="admin-help">Dört alt puan girilene kadar mevcut puan korunur.</span>}
          </output>
        </fieldset>
        <fieldset className="admin-panel admin-stack" aria-labelledby="admin-photo-fields" disabled={busy}>
          <h2 id="admin-photo-fields">Fotoğraflar</h2>
          <p className="admin-help" id="gallery-help">Kapak fotoğrafı mekan kartında görünür. JPEG, PNG veya WebP. Dosya başına en fazla 8 MB.</p>
          <label className="admin-file">Fotoğraf seç
            <input type="file" multiple accept="image/jpeg,image/png,image/webp" aria-describedby="gallery-help" onChange={addPhotos} />
          </label>
          {photoError && <p className="admin-error" role="alert">{photoError}</p>}
          {gallery.length > 0 && <ol className="admin-gallery">
            {gallery.map((entry, index) => (
              <li key={'photo' in entry ? `photo-${entry.photo.id}` : `file-${entry.id}`} data-cover={index === coverIndex || undefined}>
                <GalleryPhoto entry={entry} label={index === coverIndex ? "Kapak fotoğrafı" : `Fotoğraf ${index + 1}`} disabled={busy}
                  onChange={(focalPoint) => setGallery((current) =>
                    current.map((item, position) => position === index ? { ...item, focalPoint } : item))} />
                <label className="admin-photo-caption ui-fields">
                  <input type="text" maxLength={2000} placeholder="Fotoğraf açıklaması"
                    aria-label={`Fotoğraf ${index + 1} açıklaması`}
                    value={entry.caption ?? ('photo' in entry ? entry.photo.caption ?? '' : '')}
                    onChange={(event) => {
                      const caption = event.currentTarget.value
                      setGallery(current => current.map((item, position) => position === index ? { ...item, caption } : item))
                    }} />
                </label>
                <div className="admin-photo-controls">
                  {index === coverIndex
                    ? <span className="admin-photo-cover-label">Kapak fotoğrafı</span>
                    : <span className="admin-photo-label">Fotoğraf {index + 1}</span>}
                  <div className="admin-row-actions">
                    <button className="ui-button ui-button--secondary ui-button--compact" type="button" aria-label={`Fotoğraf ${index + 1} öne al`}
                      data-photo-move={-1} disabled={index === 0} onClick={(event) => move(index, -1, event.currentTarget)}>←</button>
                    <button className="ui-button ui-button--secondary ui-button--compact" type="button" aria-label={`Fotoğraf ${index + 1} arkaya al`}
                      data-photo-move={1} disabled={index === gallery.length - 1} onClick={(event) => move(index, 1, event.currentTarget)}>→</button>
                    <button className="ui-button ui-button--destructive ui-button--compact" type="button" aria-label={`Fotoğraf ${index + 1} sil`}
                      onClick={() => { setGallery(gallery.filter((_, position) => position !== index)); setPhotoError('') }}>Sil</button>
                  </div>
                </div>
              </li>
            ))}
          </ol>}
        </fieldset>
        {error && <p className="admin-error" role="alert">{error}</p>}
        <div className="admin-save">
          <button className="ui-button ui-button--primary" type="submit"
            disabled={busy || (!!lookup?.candidates.length && lookup.choice === undefined)}>
            {pending === 'saving' ? 'Kaydediliyor…' : 'Kaydet'}
          </button>
          <Link className="ui-button" href="/admin/places">Vazgeç</Link>
        </div>
      </form>
    </div>
  )
}
