import { useRef, useState, type PointerEvent } from 'react'
import type { FocalPoint } from './api'
import { photoObjectPosition } from './components'

const center = { x: 50, y: 50 }
const percent = (value: number) => Math.round(Math.max(0, Math.min(100, value)))

export function CoverFraming({ url, focalPoint, onChange, disabled }: {
  url: string
  focalPoint?: FocalPoint | null
  onChange: (point: FocalPoint | null) => void
  disabled: boolean
}) {
  const [failedUrl, setFailedUrl] = useState<string>()
  const point = focalPoint ?? center
  const drag = useRef<{ id: number; x: number; y: number; point: FocalPoint; width: number; height: number } | null>(null)

  function start(event: PointerEvent<HTMLImageElement>) {
    if (disabled || !event.isPrimary || event.button !== 0) return
    const image = event.currentTarget
    if (!image.naturalWidth || !image.naturalHeight) return
    const { width, height } = image.getBoundingClientRect()
    const scale = Math.max(width / image.naturalWidth, height / image.naturalHeight)
    drag.current = {
      id: event.pointerId, x: event.clientX, y: event.clientY, point,
      width: image.naturalWidth * scale - width,
      height: image.naturalHeight * scale - height,
    }
    image.setPointerCapture(event.pointerId)
  }

  function move(event: PointerEvent<HTMLImageElement>) {
    const current = drag.current
    if (disabled || !current || current.id !== event.pointerId) return
    const x = current.width > 1 ? percent(current.point.x - (event.clientX - current.x) / current.width * 100) : current.point.x
    const y = current.height > 1 ? percent(current.point.y - (event.clientY - current.y) / current.height * 100) : current.point.y
    if (point.x !== x || point.y !== y) onChange({ x, y })
  }

  if (failedUrl === url) {
    return <div className="photo-frame"><span className="photo-placeholder">Fotoğraf yüklenemedi</span></div>
  }

  return (
    <>
      <div className="photo-frame admin-cover-crop">
        <img src={url} alt="Mekan kartı kapak önizlemesi" draggable={false}
          style={{ objectPosition: photoObjectPosition(point) }} onError={() => setFailedUrl(url)}
          onPointerDown={start} onPointerMove={move} onLostPointerCapture={() => { drag.current = null }} />
      </div>
      <div className="admin-cover-controls">
        <p className="admin-help">Karttaki kırpımı ayarlamak için fotoğrafı sürükleyin veya kaydırıcıları kullanın.</p>
        <div className="admin-fields">
          <label>Yatay konum
            <input type="range" min="0" max="100" value={point.x}
              onChange={(event) => onChange({ ...point, x: event.currentTarget.valueAsNumber })} />
          </label>
          <label>Dikey konum
            <input type="range" min="0" max="100" value={point.y}
              onChange={(event) => onChange({ ...point, y: event.currentTarget.valueAsNumber })} />
          </label>
        </div>
        <button type="button" className="ui-button ui-button--compact" disabled={!focalPoint}
          onClick={() => onChange(null)}>Ortala</button>
      </div>
    </>
  )
}
