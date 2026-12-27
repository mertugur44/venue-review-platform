import assert from 'node:assert/strict'
import { test } from 'node:test'
import { build } from 'vite'
import { fileURLToPath } from 'node:url'

// Exercise the client metadata module without a browser or a running SSR server.
const output = await build({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  logLevel: 'silent',
  build: {
    write: false,
    lib: { entry: fileURLToPath(new URL('../src/seo.ts', import.meta.url)), formats: ['es'] },
  },
})
const code = [output].flat().flatMap(result => result.output).find(item => item.type === 'chunk').code
const { homeSeo, venuePageSeo, applySeo } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))

const place = {
  id: 2, name: 'Bronzo Pizza', district: 'kadıköy', city: 'istanbul', category: 'Pizza',
  short_review: 'İyi pizza.', overall_rating: 4.5, photos: [{ url: '/api/v1/places/2/photos/3' }],
}
const reviews = [
  { detail_path: '/mekanlar/1', reviewer_label: 'Ece' },
  { detail_path: '/mekanlar/2', reviewer_label: 'Deniz' },
]

test('a valid venue never starts with a noindex directive', () => {
  assert.ok(!venuePageSeo({ status: 'loading' }, []).noindex)
  const seo = venuePageSeo({ status: 'success', data: place }, reviews)
  assert.equal(seo.canonical, 'https://tadimetre.com/mekanlar/2')
  assert.equal(seo.title, 'Bronzo Pizza – Kadıköy, İstanbul | Tadimetre')
  assert.match(seo.description, /İyi pizza/)
  assert.equal(seo.structured.review.author.name, 'Deniz')
  assert.equal(seo.structured.review.reviewRating.ratingValue, 4.5)
  assert.ok(!seo.noindex)
  assert.equal(venuePageSeo({ status: 'error', error: { status: 404 } }, []).noindex, true)
  assert.ok(!venuePageSeo({ status: 'error', error: { status: 503 } }, []).noindex)
})

test('client metadata keeps pagination separate from search and tracking parameters', () => {
  assert.equal(homeSeo('?offset=12&utm_source=google', { items: [place] }).canonical,
    'https://tadimetre.com/?offset=12')
  assert.equal(homeSeo('?offset=12', { items: [] }).noindex, true)
  assert.equal(homeSeo('?q=Pizza').noindex, true)
  assert.equal(homeSeo('?city=istanbul').noindex, true)
  assert.equal(homeSeo('?category=Pizza').noindex, true)
  assert.equal(homeSeo('?min_taste_score=4').noindex, true)
  assert.equal(homeSeo('?utm_source=google').canonical, 'https://tadimetre.com/')
})

test('client head updates replace stale indexing directives and structured data', () => {
  const nodes = []
  const description = {}
  const doc = {
    querySelector: () => description,
    createElement: tag => ({ tag, remove() { nodes.splice(nodes.indexOf(this), 1) } }),
    head: { querySelectorAll: () => nodes.slice(), append: node => nodes.push(node) },
  }
  applySeo(doc, homeSeo('?q=Pizza'))
  assert.equal(nodes[0].content, 'noindex,follow')
  applySeo(doc, venuePageSeo({ status: 'loading' }, []))
  assert.equal(nodes.length, 0)
  applySeo(doc, venuePageSeo({ status: 'success', data: place }, reviews))
  assert.equal(doc.title, 'Bronzo Pizza – Kadıköy, İstanbul | Tadimetre')
  assert.match(description.content, /İyi pizza/)
  assert.equal(nodes.length, 2)
  assert.equal(nodes[0].href, 'https://tadimetre.com/mekanlar/2')
  assert.equal(JSON.parse(nodes[1].textContent).review.author.name, 'Deniz')
  applySeo(doc, venuePageSeo({ status: 'error', error: { status: 404 } }, []))
  assert.equal(nodes.length, 1)
  assert.equal(nodes[0].content, 'noindex,follow')
})
