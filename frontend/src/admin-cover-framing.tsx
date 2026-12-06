import { useId, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import type { FocalPoint, Photo } from './api'
import { PhotoFrame, photoFramingStyle } from './components'

const center = { x: 50, y: 50 }
const percent = (value: number) => Math.round(Math.max(0, Math.min(100, value)))
const zoomStep = 10
const arrowOffsets: Record<string, [number, number] | undefined> = {
  ArrowLeft: [5, 0], ArrowRight: [-5, 0], ArrowUp: [0, 5], ArrowDown: [0, -5],
}

export function PhotoFraming({ photo, label, disabled, onChange }: {
  photo: Photo
  label: string
  disabled: boolean
  onChange: (point: FocalPoint | null) => void
}) {
  const titleId = useId()
  const helpId = useId()
  const dialog = useRef<HTMLDialogElement>(null)
  const [draft, setDraft] = useState<FocalPoint | null>(null)
  const [failedUrl, setFailedUrl] = useState<string>()
  const point = draft ?? center
  const zoom = draft?.zoom ?? 100
  const drag = useRef<{ id: number; x: number; y: number; point: FocalPoint; width: number; height: number } | null>(null)

  function start(event: PointerEvent<HTMLImageElement>) {
    if (!event.isPrimary || event.button !== 0) return
    const image = event.currentTarget
    if (!image.naturalWidth || !image.naturalHeight) return
    const { clientWidth: width, clientHeight: height } = image
    const scale = Math.max(width / image.naturalWidth, height / image.naturalHeight) * zoom / 100
    drag.current = {
      id: event.pointerId, x: event.clientX, y: event.clientY, point,
      width: image.naturalWidth * scale - width,
      height: image.naturalHeight * scale - height,
    }
    image.setPointerCapture(event.pointerId)
  }

  function move(event: PointerEvent<HTMLImageElement>) {
    const current = drag.current
    if (!current || current.id !== event.pointerId) return
    const x = current.width > 1 ? percent(current.point.x - (event.clientX - current.x) / current.width * 100) : current.point.x
    const y = current.height > 1 ? percent(current.point.y - (event.clientY - current.y) / current.height * 100) : current.point.y
    setDraft((previous) => (previous ?? center).x === x && (previous ?? center).y === y ? previous : { ...current.point, x, y })
  }

  function keyMove(event: KeyboardEvent<HTMLImageElement>) {
    const offset = arrowOffsets[event.key]
    if (!offset) return
    event.preventDefault()
    setDraft({ ...point, x: percent(point.x + offset[0]), y: percent(point.y + offset[1]) })
  }

  function changeZoom(delta: number) {
    const next = Math.min(200, Math.max(100, zoom + delta))
    setDraft(next === 100 ? { x: point.x, y: point.y } : { ...point, zoom: next })
  }

  return (
    <>
      <div className="admin-cover-trigger">
        <PhotoFrame photo={photo} framed />
        <button type="button" className="admin-cover-open" aria-haspopup="dialog" aria-label={label + " — Kadrajla"} disabled={disabled}
          onClick={() => { setDraft(photo.focal_point ?? null); dialog.current?.showModal() }}>
          <span>Kadrajla</span>
        </button>
      </div>
      <dialog className="admin-cover-dialog" aria-labelledby={titleId} ref={dialog}
        onClose={() => { drag.current = null }}>
        <h3 id={titleId}>{label} kadrajı</h3>
        <p className="admin-help" id={helpId}>
          Küçük resimdeki görünümü ayarlamak için fotoğrafı sürükleyin veya ok tuşlarını kullanın.
        </p>
        <div className="photo-frame admin-cover-crop">
          {failedUrl && failedUrl === photo.url ? (
            <span className="photo-placeholder">Fotoğraf yüklenemedi</span>
          ) : (
            <img src={photo.url ?? undefined} alt="Fotoğraf kadrajı önizlemesi" loading="lazy" draggable={false} tabIndex={0}
              aria-describedby={helpId} style={photoFramingStyle(point)}
              onError={() => setFailedUrl(photo.url ?? undefined)}
              onPointerDown={start} onPointerMove={move} onLostPointerCapture={() => { drag.current = null }}
              onKeyDown={keyMove} />
          )}
        </div>
        <div className="admin-cover-actions">
          <div className="admin-cover-zoom" role="group" aria-label="Yakınlaştırma">
            <button type="button" className="ui-button ui-button--secondary ui-button--compact"
              aria-label="Uzaklaştır" disabled={zoom === 100} onClick={() => changeZoom(-zoomStep)}>−</button>
            <output aria-label="Yakınlaştırma düzeyi">%{zoom}</output>
            <button type="button" className="ui-button ui-button--secondary ui-button--compact"
              aria-label="Yakınlaştır" disabled={zoom === 200} onClick={() => changeZoom(zoomStep)}>+</button>
          </div>
          <button type="button" className="ui-button ui-button--compact" onClick={() => setDraft(null)}>Sıfırla ve ortala</button>
        </div>
        <div className="admin-cover-actions admin-cover-submit">
          <button type="button" className="ui-button ui-button--secondary" onClick={() => dialog.current?.close()}>Vazgeç</button>
          <button type="button" className="ui-button ui-button--primary"
            onClick={() => { onChange(draft); dialog.current?.close() }}>Kadrajı uygula</button>
        </div>
      </dialog>
    </>
  )
}
