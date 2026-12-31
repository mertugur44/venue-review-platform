import { createHash } from 'node:crypto'
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'
import { photoLayout, renderStaticPages } from './dist-ssr/entry-server.js'

const CATALOGUE_PATH = '/api/v1/places/catalogue?limit=13&offset=0'
const DEFAULT_TIMEOUT_MS = 45_000
const DEFAULT_COVER_TIMEOUT_MS = 15_000
const DEFAULT_RETRIES = 2
const SNAPSHOT_PAGE_SIZE = 12
const MANAGED_PHOTO_PATH = /^\/api\/v1\/places\/\d+\/photos\/\d+$/

export const SNAPSHOT_COVER_WIDTHS = [320, 480, 720]
const SNAPSHOT_COVERS_DIR = 'snapshot-covers'

function isNonEmptyString(value) {
  return typeof value === 'string' && value.trim().length > 0
}

function isValidPhoto(photo) {
  return Boolean(
    photo
    && typeof photo === 'object'
    && (photo.url === null || typeof photo.url === 'string')
    && (photo.thumbnail_urls === undefined || photo.thumbnail_urls === null || typeof photo.thumbnail_urls === 'object')
  )
}

function isValidPlaceItem(item) {
  return Boolean(
    item
    && typeof item === 'object'
    && Number.isInteger(item.id) && item.id > 0
    && isNonEmptyString(item.name)
    && isNonEmptyString(item.city)
    && isNonEmptyString(item.district)
    && isNonEmptyString(item.category)
    && typeof item.overall_rating === 'number' && Number.isFinite(item.overall_rating)
    && Array.isArray(item.photos) && item.photos.every(isValidPhoto)
    && Array.isArray(item.reviews) && item.reviews.every(review => Boolean(
      review
      && typeof review === 'object'
      && isNonEmptyString(review.detail_path)
      && typeof review.overall_rating === 'number' && Number.isFinite(review.overall_rating)
      && Array.isArray(review.photos) && review.photos.every(isValidPhoto)
    ))
  )
}

function isValidOption(option) {
  return Boolean(
    option
    && typeof option === 'object'
    && isNonEmptyString(option.city)
    && isNonEmptyString(option.district)
    && isNonEmptyString(option.category)
  )
}

export function isValidCatalogue(data) {
  return Boolean(
    data
    && typeof data === 'object'
    && Array.isArray(data.items) && data.items.every(isValidPlaceItem)
    && Array.isArray(data.options) && data.options.every(isValidOption)
    && Number.isInteger(data.limit) && data.limit > 0
    && Number.isInteger(data.offset) && data.offset >= 0
  )
}

function sanitizeCoverPhoto(photos, coverMap, includeId) {
  const cover = photos.find(photo => typeof photo.url === 'string' && photo.url.length > 0)
  if (!cover) return []
  const staticVariants = coverMap.get(cover.url)
  const sanitized = {
    ...(includeId && Number.isInteger(cover.id) ? { id: cover.id } : {}),
    url: cover.url,
    caption: null,
    focal_point: cover.focal_point ?? null,
    ...(staticVariants ? { thumbnail_urls: staticVariants } : {}),
  }
  return [sanitized]
}

/**
 * Keep only the minimum public card metadata needed for instant rendering.
 * Review bodies, pros, cons, and street addresses are intentionally excluded from static HTML/JSON.
 */
export function sanitizeCatalogueForSnapshot(catalogue, coverMap = new Map()) {
  const items = catalogue.items.slice(0, SNAPSHOT_PAGE_SIZE + 1).map(item => ({
    id: item.id,
    name: item.name,
    city: item.city,
    district: item.district,
    address: '',
    category: item.category,
    overall_rating: item.overall_rating,
    rating: item.overall_rating,
    taste_score: null,
    price_score: null,
    atmosphere_score: null,
    location_score: null,
    short_review: null,
    pros: null,
    cons: null,
    last_visit_date: item.last_visit_date ?? '',
    created_at: '',
    updated_at: '',
    creator_label: item.creator_label ?? null,
    photos: sanitizeCoverPhoto(item.photos, coverMap, true),
    reviews: item.reviews.map(review => ({
      detail_path: review.detail_path,
      reviewer_label: review.reviewer_label ?? null,
      overall_rating: review.overall_rating,
      short_review: null,
      last_visit_date: review.last_visit_date ?? '',
      photos: sanitizeCoverPhoto(review.photos, coverMap, false),
    })),
  }))

  return {
    items,
    options: catalogue.options.map(option => ({
      city: option.city,
      district: option.district,
      category: option.category,
    })),
    limit: catalogue.limit,
    offset: catalogue.offset,
  }
}

export async function downloadStaticCovers(origin, catalogue, coversDirUrl, options = {}) {
  const cleaned = (origin || '').trim().replace(/\/+$/, '')
  const coverMap = new Map()
  if (!cleaned) return coverMap
  const parsed = new URL(cleaned)
  const fetchImpl = options.fetchImpl || globalThis.fetch
  const timeoutMs = options.timeoutMs ?? DEFAULT_COVER_TIMEOUT_MS
  const widths = options.widths ?? SNAPSHOT_COVER_WIDTHS

  const photoUrls = new Set()
  for (const item of catalogue.items.slice(0, SNAPSHOT_PAGE_SIZE)) {
    const primary = item.photos.find(photo => typeof photo.url === 'string' && MANAGED_PHOTO_PATH.test(photo.url))
    if (primary) photoUrls.add(primary.url)
    for (const review of item.reviews) {
      const sibling = review.photos.find(photo => typeof photo.url === 'string' && MANAGED_PHOTO_PATH.test(photo.url))
      if (sibling) photoUrls.add(sibling.url)
    }
  }
  if (photoUrls.size === 0) return coverMap

  await mkdir(coversDirUrl, { recursive: true })

  for (const photoUrl of photoUrls) {
    const downloaded = []
    let failed = false
    for (const width of widths) {
      try {
        const response = await fetchImpl(`${parsed.origin}${photoUrl}?width=${width}`, {
          headers: { Accept: 'image/webp' },
          signal: AbortSignal.timeout(timeoutMs),
          redirect: 'error',
        })
        const contentType = response.headers.get('content-type') || ''
        if (!response.ok || !contentType.toLowerCase().includes('image/webp')) {
          throw new Error(`HTTP ${response.status} (${contentType})`)
        }
        const bytes = Buffer.from(await response.arrayBuffer())
        if (bytes.length === 0) throw new Error('Empty image body')
        downloaded.push({ width, bytes })
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error)
        console.warn(`[prerender] Cover download skipped for ${photoUrl}?width=${width} (${message})`)
        failed = true
        break
      }
    }
    if (failed || downloaded.length !== widths.length) continue

    const variants = {}
    for (const { width, bytes } of downloaded) {
      const hash = createHash('sha256').update(bytes).digest('hex').slice(0, 16)
      const filename = `cover-${hash}-${width}.webp`
      await writeFile(new URL(filename, coversDirUrl), bytes)
      variants[String(width)] = `/${SNAPSHOT_COVERS_DIR}/${filename}`
    }
    coverMap.set(photoUrl, variants)
  }

  return coverMap
}

export async function fetchPrerenderCatalogue(origin, options = {}) {
  const cleaned = (origin || '').trim().replace(/\/+$/, '')
  if (!cleaned) return undefined
  let parsed
  try {
    parsed = new URL(cleaned)
  } catch {
    console.warn('[prerender] Invalid PRERENDER_API_ORIGIN; falling back to empty shell.')
    return undefined
  }
  if (!['http:', 'https:'].includes(parsed.protocol)) {
    console.warn('[prerender] Unsupported PRERENDER_API_ORIGIN protocol; falling back to empty shell.')
    return undefined
  }

  const fetchImpl = options.fetchImpl || globalThis.fetch
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS
  const retries = options.retries ?? DEFAULT_RETRIES
  const url = parsed.origin + CATALOGUE_PATH

  for (let attempt = 1; attempt <= retries; attempt++) {
    try {
      const response = await fetchImpl(url, {
        headers: { Accept: 'application/json' },
        signal: AbortSignal.timeout(timeoutMs),
        redirect: 'error',
      })
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`)
      }
      const data = await response.json()
      if (!isValidCatalogue(data)) {
        throw new Error('Unexpected catalogue response shape')
      }
      return data
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error)
      console.warn(`[prerender] Attempt ${attempt}/${retries} failed (${message})`)
    }
  }
  return undefined
}

export async function runPrerender(env = process.env) {
  const dist = new URL('./dist/', import.meta.url)
  const coversDir = new URL(`./${SNAPSHOT_COVERS_DIR}/`, dist)
  await rm(coversDir, { recursive: true, force: true })

  const template = await readFile(new URL('index.html', dist), 'utf8')
  const bootstrap = (await readFile(new URL('./public-data.js', import.meta.url), 'utf8'))
    .replace('PHOTO_LAYOUT', JSON.stringify(photoLayout))

  const origin = env.PRERENDER_API_ORIGIN || ''
  const required = env.PRERENDER_REQUIRED === '1'
  const timeoutMs = Number(env.PRERENDER_TIMEOUT_MS) || DEFAULT_TIMEOUT_MS
  const rawCatalogue = await fetchPrerenderCatalogue(origin, { timeoutMs })
  let catalogue
  if (origin && !rawCatalogue) {
    if (required) {
      throw new Error('Prerender catalogue fetch failed while PRERENDER_REQUIRED=1')
    }
    console.warn('[prerender] Falling back to skeleton homepage shell.')
  } else if (rawCatalogue) {
    const coverMap = await downloadStaticCovers(origin, rawCatalogue, coversDir)
    catalogue = sanitizeCatalogueForSnapshot(rawCatalogue, coverMap)
    console.log(
      `[prerender] Embedded ${catalogue.items.length} minimal public catalogue items and ${coverMap.size} static covers into index.html.`,
    )
  }

  let pages
  try {
    pages = renderStaticPages(template, { catalogue })
  } catch (error) {
    if (required || !catalogue) throw error
    console.warn('[prerender] Failed to render snapshot catalogue; falling back to skeleton shell.', error)
    pages = renderStaticPages(template)
  }

  for (const [name, html] of Object.entries(pages)) {
    const page = name === 'index.html' || name === 'app.html'
      ? html.replace('<script type="module"', () => '<script id="public-data">' + bootstrap + '</script><script type="module"')
      : html
    await writeFile(new URL(name, dist), page)
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  await runPrerender()
}
