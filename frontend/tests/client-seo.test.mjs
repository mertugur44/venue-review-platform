import assert from 'node:assert/strict'
import { test } from 'node:test'
import './source-loader.mjs'

const { homeSeo, venuePageSeo, applySeo } = await import('../src/seo.ts')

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

test('structured data excludes unsafe images and reviews without an attributable author', () => {
  const data = { ...place, photos: [{ url: 'javascript:alert(1)' }, { url: 'https://[' }, { url: null }] }
  const seo = venuePageSeo({ status: 'success', data }, [])
  assert.equal(seo.structured.image, undefined)
  assert.equal(seo.structured.review, undefined)
  assert.equal(seo.canonical, 'https://tadimetre.com/mekanlar/2')
})

test('client head updates replace stale indexing directives and structured data', () => {
  const unrelated = { tag: 'meta', name: 'viewport' }
  const nodes = [unrelated]
  const description = {}
  const doc = {
    querySelector: () => description,
    createElement: tag => ({ tag, remove() { nodes.splice(nodes.indexOf(this), 1) } }),
    head: {
      querySelectorAll: selector => nodes.filter(node =>
        selector.includes(`${node.tag}[rel="${node.rel}"]`) ||
        selector.includes(`${node.tag}[name="${node.name}"]`) ||
        selector.includes(`${node.tag}[type="${node.type}"]`)),
      append: node => nodes.push(node),
    },
  }
  applySeo(doc, homeSeo('?q=Pizza'))
  assert.equal(nodes.find(node => node.name === 'robots').content, 'noindex,follow')
  applySeo(doc, venuePageSeo({ status: 'loading' }, []))
  assert.deepEqual(nodes, [unrelated])
  applySeo(doc, venuePageSeo({ status: 'success', data: place }, reviews))
  assert.equal(doc.title, 'Bronzo Pizza – Kadıköy, İstanbul | Tadimetre')
  assert.match(description.content, /İyi pizza/)
  assert.equal(nodes.length, 3)
  assert.equal(nodes.find(node => node.rel === 'canonical').href, 'https://tadimetre.com/mekanlar/2')
  assert.equal(JSON.parse(nodes.find(node => node.type === 'application/ld+json').textContent).review.author.name, 'Deniz')
  applySeo(doc, venuePageSeo({ status: 'error', error: { status: 404 } }, []))
  assert.equal(nodes.length, 2)
  assert.ok(nodes.includes(unrelated))
  assert.equal(nodes.find(node => node.name === 'robots').content, 'noindex,follow')
})
