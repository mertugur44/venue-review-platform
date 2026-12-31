// The preload and the rendered img must select the same candidate.
export const photoLayout = {
  widths: [320, 480, 640, 720, 800, 1200],
  card: { width: 480, height: 360, sizes: '(max-width: 40rem) 91vw, (width < 64rem) calc(45.5vw - 10px), (width <= 64rem) 29vw, (width < 75rem) calc(31.8vw - 73px), min(21.875rem, calc(23.875vw - 59px))' },
  gallery: { width: 528, height: 320, sizes: '(max-width: 40rem) 65.5vw, (max-width: 64rem) 38.2vw, (width < 70rem) calc(30.33vw - 11px), min(23.44rem, calc(28.44vw - 15px))' },
}

export interface PhotoSourcePhoto {
  url: string | null
  thumbnail_urls?: Record<string, string> | null
}

export interface ResolvedPhotoSources {
  src: string
  srcSet?: string
  sizes?: string
  isPublicThumbnail: boolean
}

const managedPhotoPattern = /^\/api\/v1\/places\/\d+\/photos\/\d+$/

function isSafePhotoUrl(url: string) {
  return url.startsWith('https://') || url.startsWith('http://') || url.startsWith('/')
}

export function publicThumbnailEntries(thumbnailUrls?: Record<string, string> | null): Array<[number, string]> {
  if (!thumbnailUrls) return []
  return Object.entries(thumbnailUrls)
    .map(([width, url]): [number, string] => [Number(width), typeof url === 'string' ? url.trim() : ''])
    .filter(([width, url]) => Number.isInteger(width) && width > 0 && Boolean(url) && isSafePhotoUrl(url))
    .sort((a, b) => a[0] - b[0])
}

export function resolvePhotoSources(
  photo: PhotoSourcePhoto | undefined,
  frame: 'card' | 'gallery' | undefined,
  allowPublicThumbnails = true,
): ResolvedPhotoSources | null {
  const layout = frame ? photoLayout[frame] : undefined
  if (layout && allowPublicThumbnails) {
    const entries = publicThumbnailEntries(photo?.thumbnail_urls)
    if (entries.length > 0) {
      const preferred = entries.find(([width]) => width === layout.width)
        ?? entries.find(([width]) => width >= layout.width)
        ?? entries[entries.length - 1]
      return {
        src: preferred[1],
        srcSet: entries.map(([width, url]) => `${url} ${width}w`).join(', '),
        sizes: layout.sizes,
        isPublicThumbnail: true,
      }
    }
  }

  const url = photo?.url
  if (!url) return null
  const responsive = Boolean(layout && managedPhotoPattern.test(url))
  return {
    src: url,
    srcSet: responsive ? photoLayout.widths.map(width => `${url}?width=${width} ${width}w`).join(', ') : undefined,
    sizes: responsive ? layout?.sizes : undefined,
    isPublicThumbnail: false,
  }
}
