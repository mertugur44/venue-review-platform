import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import type { FocalPoint, Photo } from './api'
import { PhotoFrame } from './components'

const center = { x: 50, y: 50 }
const cropRatio = 4 / 3
const percent = (value: number) => Math.round(Math.max(0, Math.min(100, value)))
const zoomStep = 10
const arrowOffsets: Record<string, [number, number] | undefined> = {
  ArrowLeft: [5, 0], ArrowRight: [-5, 0], ArrowUp: [0, 5], ArrowDown: [0, -5],
}

type Size = { width: number; height: number }

function sourceSize(cropWidth: number, ratio: number, zoom = 100): Size {
  const width = Math.max(cropWidth, cropWidth * ratio / cropRatio) * zoom / 100
  return { width, height: width / ratio }
}

function fittingCropWidth(stage: Size, ratio: number, initial: FocalPoint) {
  const size = sourceSize(1, ratio, initial.zoom)
  const x = Math.max(initial.x, 100 - initial.x) / 100
  const y = Math.max(initial.y, 100 - initial.y) / 100
  const spanX = 1 + 2 * x * (size.width - 1)
  const spanY = 1 / cropRatio + 2 * y * (size.height - 1 / cropRatio)
  return Math.min(stage.width / spanX, stage.height / spanY) * 0.94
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
  const stage = useRef<HTMLDivElement>(null)
  const [stageSize, setStageSize] = useState<Size>({ width: 0, height: 0 })
  const [ratio, setRatio] = useState(0)
  const [draft, setDraft] = useState<FocalPoint | null>(null)
  const [failedUrl, setFailedUrl] = useState<string>()
  const point = draft ?? center
  const zoom = draft?.zoom ?? 100
  const drag = useRef<{ id: number; x: number; y: number; point: FocalPoint } | null>(null)

  useLayoutEffect(() => {
    const element = stage.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      if (width && height) setStageSize({ width, height })
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  const width = ratio ? fittingCropWidth(stageSize, ratio, photo.focal_point ?? center) : 0
  const height = width / cropRatio
  const source = ratio ? sourceSize(width, ratio, zoom) : { width: 0, height: 0 }
  const overflowX = source.width - width
  const overflowY = source.height - height
  // These bounds reproduce public object-fit: cover, position, and scale inside the guide.
  const bounds = {
    ...source,
    left: (stageSize.width - width) / 2 - overflowX * point.x / 100,
    top: (stageSize.height - height) / 2 - overflowY * point.y / 100,
  }

  function start(event: PointerEvent<HTMLDivElement>) {
    if (!width || !event.isPrimary || event.button !== 0) return
    drag.current = { id: event.pointerId, x: event.clientX, y: event.clientY, point }
    event.currentTarget.setPointerCapture(event.pointerId)
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    const current = drag.current
    if (!current || current.id !== event.pointerId) return
    const x = overflowX > 1 ? percent(current.point.x - (event.clientX - current.x) / overflowX * 100) : current.point.x
    const y = overflowY > 1 ? percent(current.point.y - (event.clientY - current.y) / overflowY * 100) : current.point.y
    setDraft((previous) => (previous ?? center).x === x && (previous ?? center).y === y ? previous : { ...current.point, x, y })
  }

  function keyMove(event: KeyboardEvent<HTMLDivElement>) {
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
        <PhotoFrame photo={photo} />
        <button type="button" className="admin-cover-open" aria-haspopup="dialog" aria-label={label + " — Kadrajla"} disabled={disabled}
          onClick={() => { setDraft(photo.focal_point ?? null); dialog.current?.showModal() }}>
          <span>Kadrajla</span>
        </button>
      </div>
      <dialog className="admin-cover-dialog" aria-labelledby={titleId} ref={dialog}
        onClose={() => { drag.current = null }}>
        <h3 id={titleId}>{label} kadrajı</h3>
        <p className="admin-help" id={helpId}>
          Çerçevenin içi küçük resimde görünür. Fotoğrafı sürükleyin veya ok tuşlarını kullanın.
        </p>
        <div className="admin-cover-stage" ref={stage} tabIndex={0} role="group" aria-describedby={helpId}
          onPointerDown={start} onPointerMove={move} onLostPointerCapture={() => { drag.current = null }}
          onKeyDown={keyMove}>
          {failedUrl && failedUrl === photo.url ? (
            <span className="photo-placeholder">Fotoğraf yüklenemedi</span>
          ) : (
            <>
              <img src={photo.url ?? undefined} alt="Orijinal fotoğraf" loading="lazy" draggable={false}
                style={bounds}
                onLoad={(event) => setRatio(event.currentTarget.naturalWidth / event.currentTarget.naturalHeight)}
                onError={() => setFailedUrl(photo.url ?? undefined)} />
              {width > 0 && <div className="admin-crop-guide" aria-hidden="true" style={{ width, height }} />}
            </>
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
