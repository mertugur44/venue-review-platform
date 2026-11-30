import { useState, type ReactNode } from 'react'
import type { Photo, Place } from './api'
import { Link } from './navigation'

export function Rating({ value, detail = false }: { value: number; detail?: boolean }) {
  const label = detail ? String(value).replace('.', ',') : String(value)

  return (
    <span className="rating" role="img" aria-label={`5 üzerinden ${label} yıldız`}>
      <RatingStars value={value} />
      <span className="rating-value" aria-hidden="true">{label}/5</span>
    </span>
  )
}

export function RatingStars({ value }: { value: number }) {
  return (
    <span className="rating-stars" aria-hidden="true">
      {Array.from({ length: 5 }, (_, index) => {
        const fill = value - index
        if (fill > 0 && fill < 1) {
          return (
            <span key={index} className="rating-star-partial">
              <span>☆</span>
              <span className="rating-star-fill" style={{ clipPath: `inset(0 ${(1 - fill) * 100}% 0 0)` }}>★</span>
            </span>
          )
        }
        return <span key={index}>{fill > 0 ? '★' : '☆'}</span>
      })}
    </span>
  )
}

export function PhotoFrame({ photo, eager = false, fullSizeLabel }: {
  photo?: Photo
  eager?: boolean
  fullSizeLabel?: string
}) {
  const [failedUrl, setFailedUrl] = useState<string>()
  const url = photo?.url
  const unavailable = Boolean(url && url === failedUrl)

  if (url && !unavailable) {
    const picture = (
      <div className="photo-frame">
        <img
          src={url}
          alt=""
          loading={eager ? 'eager' : 'lazy'}
          decoding="async"
          onError={() => setFailedUrl(url)}
        />
      </div>
    )

    return fullSizeLabel ? (
      <a href={url} className="gallery-image-link" target="_blank" rel="noreferrer" aria-label={fullSizeLabel}>
        {picture}
      </a>
    ) : picture
  }

  return (
    <div className="photo-frame">
      <span className="photo-placeholder">
        {unavailable ? 'Fotoğraf yüklenemedi' : 'Fotoğraf eklenmemiş'}
      </span>
    </div>
  )
}

export function PlaceCard({ place, from }: { place: Place; from: string }) {
  const detail = `/mekanlar/${place.id}${from}`
  const cover = place.photos.find((photo) => photo.url)

  return (
    <article className="place-card">
      <Link href={detail} className="card-link" aria-labelledby={`place-${place.id}`}>
        <PhotoFrame photo={cover} />
        <div className="card-content">
          <p className="category">{place.category}</p>
          <h3 id={`place-${place.id}`}>{place.name}</h3>
          <p className="location">{place.district} / {place.city}</p>
          <Rating value={place.overall_rating} />
        </div>
      </Link>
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

export function StatusPanel({ children, error = false }: {
  children: ReactNode
  error?: boolean
}) {
  return <div className="status-panel" role={error ? 'alert' : 'status'}>{children}</div>
}
