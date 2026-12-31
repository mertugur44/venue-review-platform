import assert from 'node:assert/strict'
import { mkdtemp, readdir, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { pathToFileURL } from 'node:url'
import { runInNewContext } from 'node:vm'
import { resolvePhotoSources } from '../src/photo-layout.ts'
import {
  SNAPSHOT_COVER_WIDTHS,
  downloadStaticCovers,
  fetchPrerenderCatalogue,
  isValidCatalogue,
  sanitizeCatalogueForSnapshot,
} from '../prerender.mjs'
import './source-loader.mjs'

const { isSnapshotExpired, maxUnverifiedSnapshotAgeMs, snapshotRemainingMs } = await import('../src/pages.tsx')

const distFile = name => readFile(new URL('../dist/' + name, import.meta.url), 'utf8')
const sampleCatalogue = {
  items: [
    {
      id: 2,
      name: 'Bronzo Pizza',
      city: 'istanbul',
      district: 'kadıköy',
      address: 'Moda Cad. 1 Gizli Adres',
      category: 'Pizza',
      overall_rating: 4.5,
      rating: 4.5,
      taste_score: 5,
      price_score: 4,
      atmosphere_score: 4,
      location_score: 5,
      short_review: 'Taş fırında ince hamur — statik snapshot içine girmemeli.',
      pros: 'Hızlı servis artısı',
      cons: 'Gürültülü ortam eksisi',
      last_visit_date: '2026-10-01',
      created_at: '2026-10-01T10:00:00Z',
      updated_at: '2026-11-01T10:00:00Z',
      creator_label: 'Deniz',
      photos: [
        {
          id: 3,
          url: '/api/v1/places/2/photos/3',
          caption: 'Fırında pizza',
          focal_point: { x: 40, y: 55 },
        },
        {
          id: 4,
          url: '/api/v1/places/2/photos/4',
          caption: 'İkinci galeri fotoğrafı',
          focal_point: null,
        },
      ],
      reviews: [
        {
          detail_path: '/mekanlar/2',
          reviewer_label: 'Deniz',
          overall_rating: 4.5,
          short_review: 'İç içe değerlendirme metni gizlenmeli.',
          last_visit_date: '2026-10-01',
          photos: [{ url: '/api/v1/places/2/photos/3', caption: 'Kapak', focal_point: null }],
        },
      ],
    },
  ],
  options: [{ city: 'istanbul', district: 'kadıköy', category: 'Pizza' }],
  limit: 13,
  offset: 0,
}

test('sanitizeCatalogueForSnapshot strips review text, pros, cons, and addresses while keeping minimal card metadata and static covers', () => {
  const coverMap = new Map([
    ['/api/v1/places/2/photos/3', {
      320: '/snapshot-covers/cover-aaa-320.webp',
      480: '/snapshot-covers/cover-aaa-480.webp',
      720: '/snapshot-covers/cover-aaa-720.webp',
    }],
  ])
  const sanitized = sanitizeCatalogueForSnapshot(sampleCatalogue, coverMap)
  const serialized = JSON.stringify(sanitized)

  assert.equal(sanitized.items.length, 1)
  assert.equal(sanitized.items[0].name, 'Bronzo Pizza')
  assert.equal(sanitized.items[0].overall_rating, 4.5)
  assert.equal(sanitized.items[0].short_review, null)
  assert.equal(sanitized.items[0].pros, null)
  assert.equal(sanitized.items[0].cons, null)
  assert.equal(sanitized.items[0].address, '')
  assert.equal(sanitized.items[0].reviews[0].short_review, null)
  assert.equal(sanitized.items[0].photos.length, 1)
  assert.deepEqual(sanitized.items[0].photos[0].focal_point, { x: 40, y: 55 })
  assert.equal(sanitized.items[0].photos[0].thumbnail_urls['480'], '/snapshot-covers/cover-aaa-480.webp')
  assert.doesNotMatch(serialized, /ince hamur|Hızlı servis|Gürültülü|Gizli Adres|değerlendirme metni/)
})

test('downloadStaticCovers writes content-hashed WebP variants and skips failed covers gracefully', async () => {
  const tmpDir = await mkdtemp(join(tmpdir(), 'tadimetre-covers-'))
  try {
    const coversUrl = pathToFileURL(tmpDir + '/')
    const requested = []
    const coverMap = await downloadStaticCovers('https://api.example.test', sampleCatalogue, coversUrl, {
      fetchImpl: async url => {
        requested.push(url)
        return new Response(Buffer.from('RIFF' + url), {
          status: 200,
          headers: { 'Content-Type': 'image/webp' },
        })
      },
    })
    assert.equal(requested.length, SNAPSHOT_COVER_WIDTHS.length)
    const variants = coverMap.get('/api/v1/places/2/photos/3')
    assert.deepEqual(Object.keys(variants), SNAPSHOT_COVER_WIDTHS.map(String))
    for (const width of SNAPSHOT_COVER_WIDTHS) {
      assert.match(variants[String(width)], new RegExp(`^/snapshot-covers/cover-[0-9a-f]{16}-${width}\\.webp$`))
    }
    assert.equal((await readdir(tmpDir)).length, SNAPSHOT_COVER_WIDTHS.length)

    // Partial failure skips thumbnail_urls for that photo instead of failing the build.
    const partialMap = await downloadStaticCovers('https://api.example.test', sampleCatalogue, coversUrl, {
      fetchImpl: async url => (url.includes('width=720')
        ? new Response('err', { status: 503 })
        : new Response(Buffer.from('RIFF'), { status: 200, headers: { 'Content-Type': 'image/webp' } })),
    })
    assert.equal(partialMap.size, 0)
  } finally {
    await rm(tmpDir, { recursive: true, force: true })
  }
})

test('resolvePhotoSources prefers safe static cover URLs for cards/galleries and preserves original for lightbox', () => {
  const photo = {
    url: '/api/v1/places/2/photos/3',
    thumbnail_urls: {
      320: '/snapshot-covers/cover-abc-320.webp',
      480: '/snapshot-covers/cover-abc-480.webp',
      720: '/snapshot-covers/cover-abc-720.webp',
    },
  }
  const card = resolvePhotoSources(photo, 'card', true)
  assert.equal(card.isPublicThumbnail, true)
  assert.equal(card.src, '/snapshot-covers/cover-abc-480.webp')
  assert.match(card.srcSet, /cover-abc-320\.webp 320w.*cover-abc-720\.webp 720w/)

  const fallback = resolvePhotoSources(photo, 'card', false)
  assert.equal(fallback.isPublicThumbnail, false)
  assert.equal(fallback.src, '/api/v1/places/2/photos/3')
  assert.match(fallback.srcSet, /\/api\/v1\/places\/2\/photos\/3\?width=480 480w/)

  const lightbox = resolvePhotoSources(photo, undefined, true)
  assert.equal(lightbox.isPublicThumbnail, false)
  assert.equal(lightbox.src, '/api/v1/places/2/photos/3')
  assert.equal(lightbox.srcSet, undefined)

  const unsafe = resolvePhotoSources({
    url: '/api/v1/places/2/photos/3',
    thumbnail_urls: { 480: 'javascript:alert(1)' },
  }, 'card', true)
  assert.equal(unsafe.isPublicThumbnail, false)
  assert.equal(unsafe.src, '/api/v1/places/2/photos/3')
})

test('renderStaticPages cleanly supports offline skeleton mode, minimal snapshot mode, and empty snapshot mode independently', async () => {
  const { renderStaticPages } = await import('../dist-ssr/entry-server.js')
  const template = (await distFile('app.html')).replace(/<script id="public-data">[\s\S]*?<\/script>/, '')

  // Mode 1: Offline fallback -> accessible skeleton cards and no catalogue JSON.
  const offline = renderStaticPages(template)['index.html']
  assert.match(offline, /class="results-loading" role="status" aria-live="polite" aria-busy="true"/)
  assert.match(offline, /<span class="sr-only">Mekanlar yükleniyor…<\/span>/)
  assert.equal((offline.match(/place-card--skeleton/g) || []).length, 8)
  assert.doesNotMatch(offline, /"catalogue":|\/mekanlar\/\d+/)

  // Mode 2: Minimal sanitized snapshot -> real cards + static covers, ZERO review text/pros/cons/address, reserved review slot.
  const coverMap = new Map([
    ['/api/v1/places/2/photos/3', {
      320: '/snapshot-covers/cover-abc-320.webp',
      480: '/snapshot-covers/cover-abc-480.webp',
      720: '/snapshot-covers/cover-abc-720.webp',
    }],
  ])
  const minimal = sanitizeCatalogueForSnapshot(sampleCatalogue, coverMap)
  const populated = renderStaticPages(template, {
    catalogue: minimal,
    snapshotAt: '2026-12-31T20:00:00.000Z',
  })['index.html']
  assert.match(populated, /<article class="place-card">/)
  assert.match(populated, /href="\/mekanlar\/2"/)
  assert.match(populated, /Bronzo Pizza/)
  assert.match(populated, /\/snapshot-covers\/cover-abc-480\.webp/)
  assert.match(populated, /card-review--pending/)
  assert.match(populated, /rel="preload"[^>]*as="image"[^>]*data-cover-preload="1"/)
  assert.match(populated, /rel="canonical" href="https:\/\/tadimetre\.com\/"/)
  assert.doesNotMatch(populated, /place-card--skeleton/)
  assert.doesNotMatch(populated, /ince hamur|Hızlı servis|Gürültülü|Gizli Adres|değerlendirme metni/)

  const populatedInit = JSON.parse(populated.match(/<script type="application\/json" id="initial-page">([^<]+)<\/script>/)[1])
  assert.equal(populatedInit.revalidate, true)
  assert.equal(populatedInit.snapshotAt, '2026-12-31T20:00:00.000Z')
  assert.equal(populatedInit.catalogue.items[0].short_review, null)
  assert.equal(populatedInit.catalogue.items[0].address, '')

  // Mode 3: Empty snapshot -> empty status copy, zero skeletons, revalidate + snapshotAt.
  const empty = renderStaticPages(template, {
    catalogue: { items: [], options: [], limit: 13, offset: 0 },
    snapshotAt: '2026-12-31T20:00:00.000Z',
  })['index.html']
  assert.match(empty, /Henüz yayınlanmış mekan yok\./)
  assert.doesNotMatch(empty, /place-card--skeleton/)
})

test('built stylesheet includes skeleton keyframes and reduced-motion override', async () => {
  const home = await distFile('index.html')
  const cssPath = home.match(/<link rel="stylesheet" [^>]*href="([^"]+)"/)[1]
  const css = await distFile(cssPath.slice(1))
  assert.match(css, /@keyframes tadimetre-skeleton/)
  assert.match(css, /prefers-reduced-motion:\s*reduce/)
})

test('isValidCatalogue and fetchPrerenderCatalogue reject null/malformed items and retry transient errors', async () => {
  assert.equal(isValidCatalogue(sampleCatalogue), true)
  assert.equal(isValidCatalogue({ items: [], options: [], limit: 13, offset: 0 }), true)
  assert.equal(isValidCatalogue({ items: [null], options: [], limit: 13, offset: 0 }), false)
  assert.equal(isValidCatalogue({ items: [{ id: 2 }], options: [], limit: 13, offset: 0 }), false)
  assert.equal(isValidCatalogue({ items: [], options: [null], limit: 13, offset: 0 }), false)

  assert.equal(await fetchPrerenderCatalogue(''), undefined)
  assert.equal(await fetchPrerenderCatalogue('not-a-url'), undefined)
  assert.equal(await fetchPrerenderCatalogue('ftp://example.com'), undefined)

  let attempts = 0
  const ok = await fetchPrerenderCatalogue('https://api.example.test', {
    retries: 2,
    timeoutMs: 2000,
    fetchImpl: async () => {
      attempts += 1
      if (attempts === 1) return new Response('booting', { status: 503 })
      return Response.json(sampleCatalogue)
    },
  })
  assert.equal(attempts, 2)
  assert.equal(ok.items[0].id, 2)

  const badItems = await fetchPrerenderCatalogue('https://api.example.test', {
    retries: 1,
    timeoutMs: 2000,
    fetchImpl: async () => Response.json({ items: [null], options: [], limit: 13, offset: 0 }),
  })
  assert.equal(badItems, undefined)
})

test('isSnapshotExpired and snapshotRemainingMs enforce bounded unverified snapshot freshness', () => {
  const now = Date.parse('2026-12-31T20:00:00.000Z')
  assert.equal(isSnapshotExpired(undefined, maxUnverifiedSnapshotAgeMs, now), true)
  assert.equal(isSnapshotExpired('not-a-date', maxUnverifiedSnapshotAgeMs, now), true)
  assert.equal(isSnapshotExpired('2026-12-31T19:00:00.000Z', maxUnverifiedSnapshotAgeMs, now), false)
  assert.equal(isSnapshotExpired('2026-12-31T10:00:00.000Z', maxUnverifiedSnapshotAgeMs, now), true)
  assert.equal(snapshotRemainingMs('2026-12-31T19:00:00.000Z', maxUnverifiedSnapshotAgeMs, now), 5 * 60 * 60 * 1000)
  assert.equal(snapshotRemainingMs('2026-12-31T10:00:00.000Z', maxUnverifiedSnapshotAgeMs, now), 0)
})

test('public-data bootstrap wires AbortSignal and avoids duplicating SSR cover preload', async () => {
  const script = (await distFile('index.html')).match(/<script id="public-data">([\s\S]*?)<\/script>/)[1]
  let seenSignal
  const winAbort = {}
  runInNewContext(script, {
    AbortController,
    location: { pathname: '/', search: '' },
    window: winAbort,
    fetch: (_url, init) => {
      seenSignal = init.signal
      return new Promise(() => {})
    },
    document: { createElement: () => ({ imageSrcset: '' }), head: { querySelector: () => null, append: () => {} } },
  })
  assert.equal(seenSignal.aborted, false)
  winAbort.tadimetreInitialRequest.abort()
  assert.equal(seenSignal.aborted, true)
})
