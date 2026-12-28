import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { after, before, test } from 'node:test'

const place = {
  id: 2, name: 'Bronzo Pizza', city: 'istanbul', district: 'kadıköy', category: 'Pizza',
  address: 'Moda Cad. 1', overall_rating: 4.5, rating: 4.5, taste_score: 5, price_score: 4,
  atmosphere_score: 4, location_score: 5, last_visit_date: '2026-10-01',
  created_at: '2026-10-01T10:00:00Z', updated_at: '2026-11-01T10:00:00Z',
  short_review: 'İyi pizza </script><script>alert(1)</script>', pros: null, cons: null,
  photos: [{ id: 3, url: '/api/v1/places/2/photos/3', caption: 'Fırında pizza', focal_point: null }],
}
const reviews = [
  { ...place, detail_path: '/mekanlar/2', reviewer_label: 'Deniz' },
  { ...place, detail_path: '/mekanlar/4', reviewer_label: 'Ece', overall_rating: 3, short_review: 'Başka bir yorum' },
]
const catalogue = { items: [{ ...place, creator_label: 'Deniz', reviews }], options: [place], offset: 0, limit: 13 }
const requests = []
let site, api, base
const listen = server => new Promise(resolve => server.listen(0, '127.0.0.1', () => {
  resolve('http://127.0.0.1:' + server.address().port)
}))

before(async () => {
  api = createServer((req, res) => {
    const url = new URL(req.url, 'http://localhost')
    requests.push(url.pathname)
    res.setHeader('Content-Type', 'application/json')
    if (url.pathname.endsWith('/catalogue')) {
      const offset = Number(url.searchParams.get('offset'))
      const items = url.searchParams.get('q') === 'none' || offset === 24 ? [] : offset === 0 ? Array.from({ length: 13 }, (_, i) => ({
        ...catalogue.items[0], id: i + 2,
      })) : catalogue.items
      return res.end(JSON.stringify({ ...catalogue, items, offset }))
    }
    if (url.pathname.endsWith('/sitemap.xml')) {
      res.setHeader('Content-Type', 'application/xml')
      return res.end('<urlset><url><loc>https://tadimetre.com/mekanlar/2</loc></url></urlset>')
    }
    if (url.pathname.endsWith('/5/reviews')) {
      return res.end(JSON.stringify({ ...place, reviews: [{ ...reviews[0], detail_path: '/mekanlar/5', reviewer_label: null }] }))
    }
    if (url.pathname.endsWith('/5')) return res.end(JSON.stringify({ ...place, id: 5, photos: [], short_review: null }))
    if (url.pathname.endsWith('/2/reviews')) return res.end(JSON.stringify({ ...place, reviews }))
    if (url.pathname.endsWith('/2')) return res.end(JSON.stringify(place))
    if (url.pathname.endsWith('/admin/session')) {
      res.setHeader('Set-Cookie', ['a=1; HttpOnly', 'b=2; HttpOnly'])
      return req.pipe(res)
    }
    res.statusCode = url.pathname.endsWith('/9') ? 503 : 404
    res.end('{}')
  })
  const backend = await listen(api)
  const { createSite } = await import('../server.mjs')
  site = createSite(backend)
  base = await listen(site)
})

after(() => {
  site?.close()
  api?.close()
})

async function page(path) {
  const response = await fetch(base + path, { redirect: 'manual' })
  return { response, html: await response.text() }
}

test('homepage includes crawlable cards and pagination in the first response', async () => {
  const count = requests.length
  const { html, response } = await page('/')
  assert.equal(response.status, 200)
  assert.match(html, /<h1[^>]*>Gitmeye değer mi/)
  assert.match(html, /href="\/mekanlar\/2"/)
  assert.match(html, /href="\/\?offset=12"/)
  assert.match(html, /rel="canonical" href="https:\/\/tadimetre.com\/"/)
  assert.equal(requests.length - count, 1)
  assert.equal((html.match(/<article /g) || []).length, 12)
  assert.match(html, /fetchpriority="high"/i)
  assert.match(html, /<img [^>]*width="480" height="360"/)
  assert.match(html, /srcSet="[^"]*width=320 320w[^"]*width=640 640w/i)
  assert.match(html, /srcSet="[^"]*width=480 480w/i)
  assert.match(html, /<a [^>]*href="\/mekanlar\/4"/)
})

test('venue response has one canonical, attributed review and safe JSON-LD', async () => {
  const { html, response } = await page('/mekanlar/2?offset=12')
  assert.equal(response.status, 200)
  assert.equal(response.headers.get('cache-control'), 'no-store')
  assert.match(html, /<title>Bronzo Pizza – Kadıköy, İstanbul \| Tadimetre<\/title>/)
  assert.match(html, /<h1[^>]*>Bronzo Pizza<\/h1>/)
  assert.equal((html.match(/rel="canonical"/g) || []).length, 1)
  assert.match(html, /rel="canonical" href="https:\/\/tadimetre.com\/mekanlar\/2"/)
  assert.equal((html.match(/name="description"/g) || []).length, 1)
  assert.match(html, /alt="Fırında pizza"/)
  assert.match(html, /<img [^>]*width="528" height="320"/)
  assert.match(html, /<dd>Deniz<\/dd>/)
  assert.match(html, /href="\/mekanlar\/4\?offset=12"/)
  assert.doesNotMatch(html, /<script>alert/)
  const data = JSON.parse(html.match(/<script type="application\/ld\+json">([^<]+)<\/script>/)[1])
  assert.equal(data.review.author.name, 'Deniz')
  assert.equal(data.review.reviewRating.ratingValue, 4.5)
  assert.equal(data.review.reviewBody, place.short_review)
  assert.equal(data.aggregateRating, undefined)
  assert.match(html, /<a [^>]*href="\/\?offset=12"/)
})

test('missing documents, assets and upstream failures have distinct statuses', async () => {
  for (const path of ['/mekanlar/1', '/mekanlar/0', '/mekanlar/abc', '/unknown', '/assets/missing.js']) {
    assert.equal((await page(path)).response.status, 404, path)
  }
  assert.equal((await page('/mekanlar/9')).response.status, 503)
  assert.equal((await page('/mekanlar/2/')).response.headers.get('location'), '/mekanlar/2')
  assert.match((await page('/admin/login')).response.headers.get('x-robots-tag'), /noindex/)
  assert.match((await page('/gizlilik')).html, /<h1[^>]*>Gizlilik ve çerezler/)
})

test('search, empty results and pagination receive different indexing directives', async () => {
  for (const path of ['/?q=Pizza', '/?city=istanbul', '/?offset=24']) {
    assert.match((await page(path)).html, /name="robots" content="noindex,follow"/)
  }
  const { html } = await page('/?offset=12&utm_source=google')
  assert.match(html, /rel="canonical" href="https:\/\/tadimetre.com\/\?offset=12"/)
  assert.doesNotMatch(html, /noindex/)
})

test('discovery endpoints return plain text and XML', async () => {
  const robots = await page('/robots.txt')
  assert.match(robots.response.headers.get('content-type'), /text\/plain/)
  assert.match(robots.html, /Sitemap: https:\/\/tadimetre.com\/sitemap.xml/)
  const sitemap = await page('/sitemap.xml')
  assert.match(sitemap.response.headers.get('content-type'), /application\/xml/)
  assert.match(sitemap.html, /<loc>https:\/\/tadimetre.com\/mekanlar\/2<\/loc>/)
})

test('the frontend forwards request bodies and multiple session cookies', async () => {
  const response = await fetch(base + '/api/v1/admin/session', { method: 'POST', body: 'test request' })
  assert.equal(await response.text(), 'test request')
  assert.deepEqual(response.headers.getSetCookie(), ['a=1; HttpOnly', 'b=2; HttpOnly'])
  assert.equal(response.headers.get('x-robots-tag'), 'noindex')
})

test('hashed frontend assets are compressed and cacheable, server code stays private', async () => {
  const { html } = await page('/')
  const script = html.match(/<script type="module" [^>]*src="([^"]+)"/)[1]
  const response = await fetch(base + script, { headers: { 'Accept-Encoding': 'br' } })
  assert.equal(response.headers.get('content-encoding'), 'br')
  assert.match(response.headers.get('cache-control'), /immutable/)
  assert.equal((await page('/server/entry-server.js')).response.status, 404)
})

test('missing review data does not invent review, image or author markup', async () => {
  const { html } = await page('/mekanlar/5')
  const data = JSON.parse(html.match(/<script type="application\/ld\+json">([^<]+)<\/script>/)[1])
  assert.equal(data.review, undefined)
  assert.equal(data.image, undefined)
  assert.doesNotMatch(html, /name="description"[^>]*fotoğrafları/)
})

test('an empty search is excluded from indexing', async () => {
  const { html } = await page('/?q=none')
  assert.match(html, /name="robots" content="noindex,follow"/)
  assert.doesNotMatch(html, /rel="canonical"/)
})

test('head and client state are unique, escaped and consistent across direct visits', async () => {
  const { html } = await page('/mekanlar/2')
  assert.equal((html.match(/<title>/g) || []).length, 1)
  const initial = JSON.parse(html.match(/id="initial-page">([^<]+)<\/script>/)[1])
  assert.equal(initial.venue.place.short_review, place.short_review)
  assert.equal(initial.venue.reviews.length, 2)
  assert.doesNotMatch(html, /<script>alert/)
  assert.equal((await page('/mekanlar/2/?offset=12')).response.headers.get('location'), '/mekanlar/2?offset=12')
  assert.match((await page('/mekanlar/1')).html, /name="robots" content="noindex,follow"/)
})
