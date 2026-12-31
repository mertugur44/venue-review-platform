import { useEffect, useRef, useState, type ReactNode } from 'react'
import { type CatalogueItem, type FocalPoint, type Photo } from './api'
import { Link } from './navigation'
import { photoLayout, resolvePhotoSources } from './photo-layout'
import './tadimetre.css'

export function displayLabel(value: string) {
  return value.charAt(0).toLocaleUpperCase('tr-TR') + value.slice(1)
}

export function TadimetreWordmark({ href }: { href?: string }) {
  const text = <><span aria-hidden="true">tadi</span><span aria-hidden="true">metre</span></>
  return href
    ? <Link href={href} className="tadimetre-wordmark" aria-label="Tadimetre">{text}</Link>
    : <span className="tadimetre-wordmark" role="img" aria-label="Tadimetre">{text}</span>
}

const digitSegments = [
  'M4 1H14L16 3L14 5H4L2 3Z',
  'M15 6L17 4L18 5V13L16 15L14 13V7Z',
  'M15 19L17 17L18 18V26L16 28L14 26V20Z',
  'M4 27H14L16 29L14 31H4L2 29Z',
  'M1 18L2 17L4 19V26L2 28L0 26V19Z',
  'M1 5L2 4L4 6V13L2 15L0 13V6Z',
  'M4 14H14L16 16L14 18H4L2 16Z',
]

const activeSegments = ['012345', '12', '01346', '01236', '1256', '02356']

function SegmentedDigit({ digit, x }: { digit: number; x: number }) {
  return (
    <g transform={`translate(${x} 0)`}>
      {[...activeSegments[digit]].map((segment) => (
        <path key={segment} d={digitSegments[Number(segment)]} />
      ))}
    </g>
  )
}

function getTadimetreLevel(rating: number) {
  return Math.floor(rating)
}

export function TadimetreScore({ value }: { value: number }) {
  const score = value.toFixed(1)
  const [whole, fraction] = score.split('.')

  return (
    <span className="tadimetre-score" data-level={getTadimetreLevel(value)} role="img" aria-label={`Tadimetre, 5 üzerinden ${score.replace('.', ',')}`}>
      <span className="tadimetre-score-label" aria-hidden="true">TADİMETRE</span>
      <span className="tadimetre-score-screen" aria-hidden="true">
        <svg viewBox="0 0 46 32" fill="currentColor" focusable="false">
          <SegmentedDigit digit={Number(whole)} x={0} />
          <rect x="21" y="27" width="4" height="4" rx=".5" />
          <SegmentedDigit digit={Number(fraction)} x={28} />
        </svg>
        <span className="tadimetre-score-scale">/5</span>
      </span>
    </span>
  )
}

export function photoFramingStyle(point?: FocalPoint | null) {
  if (!point) return undefined
  const position = `${point.x}% ${point.y}%`
  return {
    objectPosition: position,
    transformOrigin: position,
    transform: point.zoom && point.zoom > 100 ? `scale(${point.zoom / 100})` : undefined,
  }
}

export function PhotoFrame({ photo, eager = false, fullSizeLabel, framed = false, alt = "", frame }: {
  framed?: boolean
  photo?: Omit<Photo, 'id'>
  eager?: boolean
  fullSizeLabel?: string
  alt?: string
  frame?: 'card' | 'gallery'
}) {
  const imgRef = useRef<HTMLImageElement>(null)
  const [failedThumbSrc, setFailedThumbSrc] = useState<string>()
  const [failedUrl, setFailedUrl] = useState<string>()
  const primary = resolvePhotoSources(photo, frame, true)
  const useFallback = Boolean(primary?.isPublicThumbnail && failedThumbSrc === primary.src)
  const resolved = useFallback ? resolvePhotoSources(photo, frame, false) : primary
  const url = photo?.url ?? resolved?.src ?? null
  const unavailable = Boolean(resolved && !resolved.isPublicThumbnail && resolved.src === failedUrl)

  useEffect(() => {
    const img = imgRef.current
    if (!img || !resolved || unavailable) return
    if (img.complete && img.naturalWidth === 0) {
      if (resolved.isPublicThumbnail && photo?.url) setFailedThumbSrc(resolved.src)
      else setFailedUrl(resolved.src)
    }
  }, [resolved?.src, resolved?.isPublicThumbnail, photo?.url, unavailable])

  if (resolved && !unavailable) {
    const layout = frame && photoLayout[frame]
    const picture = (
      <div className="photo-frame">
        <img
          ref={imgRef}
          src={resolved.src}
          alt={alt}
          width={layout?.width}
          height={layout?.height}
          srcSet={resolved.srcSet}
          sizes={resolved.sizes}
          fetchPriority={eager && layout ? 'high' : undefined}
          style={framed ? photoFramingStyle(photo?.focal_point) : undefined}
          loading={eager ? 'eager' : 'lazy'}
          decoding="async"
          onError={() => {
            if (resolved.isPublicThumbnail && photo?.url) setFailedThumbSrc(resolved.src)
            else setFailedUrl(resolved.src)
          }}
        />
      </div>
    )

    return fullSizeLabel && url ? (
      <a href={url} className="gallery-image-link" target="_blank" rel="noreferrer" aria-label={fullSizeLabel}>
        {picture}
      </a>
    ) : picture
  }

  return (
    <div className="photo-frame">
      <span className="photo-placeholder">
        {unavailable || (primary?.isPublicThumbnail && failedThumbSrc === primary.src)
          ? 'Fotoğraf yüklenemedi'
          : 'Fotoğraf eklenmemiş'}
      </span>
    </div>
  )
}

const visitDateFormat = new Intl.DateTimeFormat('tr-TR', { dateStyle: 'long', timeZone: 'UTC' })

const visitMonthFormat = new Intl.DateTimeFormat('tr-TR', { month: 'long', year: 'numeric', timeZone: 'UTC' })
const compactVisitDateFormat = new Intl.DateTimeFormat('tr-TR', { dateStyle: 'medium', timeZone: 'UTC' })

export function VisitDate({ date, compact = false }: { date: string; compact?: boolean }) {
  const label = date.length === 4 ? date
    : date.length === 7 ? visitMonthFormat.format(new Date(date + '-01'))
      : (compact ? compactVisitDateFormat : visitDateFormat).format(new Date(date))
  return <time dateTime={date}>{label}</time>
}

export function PlaceCard({ place, from, first, reviewPending = false }: {
  place: CatalogueItem; from: string; first: boolean; reviewPending?: boolean
}) {
  const { reviews } = place
  const [selectedPath, setSelectedPath] = useState<string>()
  const representativePath = `/mekanlar/${place.id}`
  const activePath = selectedPath ?? representativePath
  const evaluation = reviews.find((item) => item.detail_path === activePath) ?? place
  const cover = evaluation.photos.find((photo) => photo.url)
  const review = evaluation.short_review?.trim()
  const creatorLabel = ('reviewer_label' in evaluation ? evaluation.reviewer_label : place.creator_label)?.trim()
  const hasMultipleReviews = reviews.length > 1

  return (
    <article className="place-card">
      <Link href={activePath + from} className="card-link" aria-labelledby={`place-${place.id}`}>
        <PhotoFrame photo={cover} framed eager={first} frame="card" />
        <div className="card-content">
          <h3 id={`place-${place.id}`}>{place.name}</h3>
          <div>
            <p className="category">{displayLabel(place.category)}</p>
            <p className="location">{displayLabel(place.district)} / {displayLabel(place.city)}</p>
          </div>
          <TadimetreScore value={evaluation.overall_rating} />
          <p className="card-visit">
            {evaluation.last_visit_date && <VisitDate date={evaluation.last_visit_date} compact />}
            {creatorLabel && <span>{creatorLabel}</span>}
          </p>
          {review
            ? <p className="card-review">{review}</p>
            : reviewPending && <p className="card-review card-review--pending" aria-hidden="true" />}
        </div>
      </Link>
      {hasMultipleReviews && (
        <div className="card-reviewers" role="group" aria-label={`${place.name} değerlendirmeleri`}>
          <p>{reviews.length} değerlendirme</p>
          <div className="card-reviewer-controls">
            {reviews.map(({ detail_path, reviewer_label }, index) => (
              <Link
                key={detail_path}
                href={detail_path + from}
                role="button"
                aria-pressed={activePath === detail_path}
                onClick={(event) => {
                  if (event.button !== 0 || event.ctrlKey || event.shiftKey || event.altKey || event.metaKey) return
                  event.preventDefault()
                  setSelectedPath(detail_path)
                }}
                onKeyDown={(event) => {
                  if (event.key === ' ') {
                    event.preventDefault()
                    setSelectedPath(detail_path)
                  }
                }}
              >
                {reviewer_label?.trim() || `Değerlendirme ${index + 1}`}
              </Link>
            ))}
          </div>
        </div>
      )}
    </article>
  )
}

export function PhotoGallery({ photos }: { photos: Photo[] }) {
  const visiblePhotos = photos.filter((photo) => photo.url)

  return (
    <section className="gallery-section" aria-labelledby="gallery-title">
      <h2 id="gallery-title">Fotoğraflar</h2>
      <div className="gallery">
        {visiblePhotos.length === 0 && <PhotoFrame />}
        {visiblePhotos.map((photo, index) => (
          <figure key={photo.id}>
            <PhotoFrame
              photo={photo}
              eager={index === 0}
              fullSizeLabel={(photo.caption?.trim() || `Fotoğraf ${index + 1}`) + ' · Tam boy görüntüle (yeni sekme)'}
            />
            {photo.caption && <figcaption>{photo.caption}</figcaption>}
          </figure>
        ))}
      </div>
    </section>
  )
}

export function PlaceCardSkeletonGrid({ count = 8 }: { count?: number }) {
  return (
    <div className="results-loading" role="status" aria-live="polite" aria-busy="true">
      <span className="sr-only">Mekanlar yükleniyor…</span>
      <div className="card-grid card-grid--skeleton" aria-hidden="true">
        {Array.from({ length: count }, (_, index) => (
          <article className="place-card place-card--skeleton" key={index}>
            <div className="card-link">
              <div className="photo-frame skeleton-block" />
              <div className="card-content">
                <div className="skeleton-line skeleton-line--title" />
                <div className="skeleton-meta">
                  <span className="skeleton-line skeleton-line--category" />
                  <span className="skeleton-line skeleton-line--location" />
                </div>
                <div className="skeleton-badge" />
                <div className="skeleton-line skeleton-line--visit" />
                <div className="skeleton-review">
                  <span className="skeleton-line" />
                  <span className="skeleton-line skeleton-line--short" />
                </div>
              </div>
            </div>
          </article>
        ))}
      </div>
    </div>
  )
}

export function StatusPanel({ children, error = false }: {
  children: ReactNode
  error?: boolean
}) {
  return <div className="status-panel" role={error ? 'alert' : 'status'}>{children}</div>
}
