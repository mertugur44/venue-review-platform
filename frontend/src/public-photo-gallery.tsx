import { useEffect, useRef, useState } from 'react'
import type { Photo } from './api'
import { PhotoFrame } from './components'
import './public-photo-gallery.css'

function photoAlt(photo: Photo, name: string, index: number) {
  return photo.caption?.trim() || name + ' · Fotoğraf ' + (index + 1)
}

export function PublicPhotoGallery({ photos, name }: { photos: Photo[]; name: string }) {
  const visiblePhotos = photos.filter((photo) => photo.url)
  const photoCount = visiblePhotos.length
  const trackRef = useRef<HTMLDivElement>(null)
  const opener = useRef<HTMLButtonElement>(null)
  const [edges, setEdges] = useState({ previous: false, next: false })
  const [selected, setSelected] = useState<number | null>(null)

  function updateEdges() {
    const track = trackRef.current
    if (!track) return

    const previous = track.scrollLeft > 1
    const next = track.scrollLeft + track.clientWidth < track.scrollWidth - 1
    setEdges((current) => current.previous === previous && current.next === next
      ? current
      : { previous, next })
  }

  useEffect(() => {
    const track = trackRef.current
    if (!track) return

    const observer = new ResizeObserver(updateEdges)
    observer.observe(track)
    if (track.firstElementChild) observer.observe(track.firstElementChild)
    return () => observer.disconnect()
  }, [photoCount])

  function scroll(direction: number) {
    const track = trackRef.current
    const first = track?.children[0]
    const second = track?.children[1]
    if (!track || !first || !second) return

    const step = second.getBoundingClientRect().left - first.getBoundingClientRect().left
    track.scrollBy({ left: direction * step })
  }

  const selectedPhoto = selected === null ? undefined : visiblePhotos[selected]

  return (
    <section className="public-gallery" aria-labelledby="gallery-title">
      <div className="public-gallery-heading">
        <h2 id="gallery-title">Fotoğraflar</h2>
        {(edges.previous || edges.next) && (
          <div className="public-gallery-controls" aria-label="Galeri gezinme" role="group">
            <button className="ui-button" type="button" aria-label="Galeriyi sola kaydır" aria-controls="public-gallery-track" disabled={!edges.previous} onClick={() => scroll(-1)}>←</button>
            <button className="ui-button" type="button" aria-label="Galeriyi sağa kaydır" aria-controls="public-gallery-track" disabled={!edges.next} onClick={() => scroll(1)}>→</button>
          </div>
        )}
      </div>
      <div className="public-gallery-track" id="public-gallery-track" ref={trackRef} onScroll={updateEdges}>
        {photoCount === 0 && <PhotoFrame />}
        {visiblePhotos.map((photo, index) => (
          <figure key={photo.id}>
            <div className="public-gallery-thumbnail-wrap">
              <PhotoFrame photo={photo} eager={index === 0} framed frame="gallery" alt={photoAlt(photo, name, index)} />
              <button
                className="public-gallery-thumbnail"
                type="button"
                aria-haspopup="dialog"
                aria-label={`${index + 1}. fotoğrafı büyüt${photo.caption ? `: ${photo.caption}` : ''}`}
                onClick={(event) => {
                  opener.current = event.currentTarget
                  setSelected(index)
                }}
              />
            </div>
            {photo.caption && <figcaption>{photo.caption}</figcaption>}
          </figure>
        ))}
      </div>
      {selected !== null && selectedPhoto && (
        <PhotoLightbox
          photo={selectedPhoto}
          alt={photoAlt(selectedPhoto, name, selected)}
          index={selected}
          count={photoCount}
          step={(direction) => setSelected((current) => current === null
            ? null
            : (current + direction + photoCount) % photoCount)}
          onClose={() => {
            setSelected(null)
            opener.current?.focus({ preventScroll: true })
          }}
        />
      )}
    </section>
  )
}

function PhotoLightbox({ photo, alt, index, count, step, onClose }: {
  alt: string
  photo: Photo
  index: number
  count: number
  step: (direction: number) => void
  onClose: () => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const backdropPress = useRef(false)
  const swipe = useRef<{ id: number; x: number; y: number } | null>(null)
  const multiple = count > 1

  useEffect(() => {
    const dialog = dialogRef.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])

  function close() {
    dialogRef.current?.close()
    onClose()
  }

  return (
    <dialog
      className="public-photo-lightbox"
      ref={dialogRef}
      aria-label="Fotoğraf galerisi"
      onCancel={(event) => {
        event.preventDefault()
        close()
      }}
      onPointerDown={(event) => {
        backdropPress.current = event.target === event.currentTarget
      }}
      onClick={(event) => {
        if (backdropPress.current && event.target === event.currentTarget) close()
      }}
      onKeyDown={(event) => {
        if (!multiple || event.altKey || event.ctrlKey || event.metaKey) return
        if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return

        event.preventDefault()
        step(event.key === 'ArrowLeft' ? -1 : 1)
      }}
    >
      <div className="public-photo-lightbox-content">
        <div className="public-photo-lightbox-toolbar">
          <button autoFocus className="ui-button public-photo-lightbox-close" type="button" aria-label="Fotoğrafı kapat" onClick={close}>
            <span className="public-photo-lightbox-icon" aria-hidden="true" />
          </button>
        </div>
        <div className="public-photo-lightbox-stage">
          <div
            className="public-photo-lightbox-image"
            onPointerDown={(event) => {
              if (!multiple || !event.isPrimary || event.button !== 0) return
              swipe.current = { id: event.pointerId, x: event.clientX, y: event.clientY }
              event.currentTarget.setPointerCapture(event.pointerId)
            }}
            onPointerUp={(event) => {
              const start = swipe.current
              if (start?.id !== event.pointerId) return
              swipe.current = null

              const dx = event.clientX - start.x
              const dy = event.clientY - start.y
              if (Math.abs(dx) >= 40 && Math.abs(dx) > Math.abs(dy)) step(dx > 0 ? -1 : 1)
            }}
            onPointerCancel={() => { swipe.current = null }}
            onDragStart={(event) => event.preventDefault()}
          >
            <PhotoFrame key={photo.id} photo={photo} alt={alt} eager />
          </div>
          {multiple && <button className="ui-button public-photo-lightbox-prev" type="button" aria-label="Önceki fotoğraf" onClick={() => step(-1)}>
            <span className="public-photo-lightbox-icon" aria-hidden="true" />
          </button>}
          {multiple && <button className="ui-button public-photo-lightbox-next" type="button" aria-label="Sonraki fotoğraf" onClick={() => step(1)}>
            <span className="public-photo-lightbox-icon" aria-hidden="true" />
          </button>}
        </div>
        <p className="public-photo-lightbox-caption" role="status">
          <span>{index + 1} / {count}</span>
          {photo.caption && <span>{photo.caption}</span>}
        </p>
      </div>
    </dialog>
  )
}
