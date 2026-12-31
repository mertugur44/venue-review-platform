import assert from 'node:assert/strict'
import { readFile, readdir } from 'node:fs/promises'
import { test } from 'node:test'
import { runInNewContext } from 'node:vm'
import { getVenuePage } from '../src/api.ts'

const file = name => readFile(new URL('../dist/' + name, import.meta.url), 'utf8')

test('the static build renders stable pages without storing live editorial data when snapshot origin is unset', async () => {
  const home = await file('index.html')
  assert.match(home, /<h1[^>]*>Gitmeye değer mi/)
  assert.match(home, /rel="canonical" href="https:\/\/tadimetre.com\/"/)
  assert.match(home, /<form [^>]*role="search"/)
  assert.match(home, /href="\/gizlilik"/)
  if (!process.env.PRERENDER_API_ORIGIN) {
    assert.doesNotMatch(home, /"catalogue":|\/mekanlar\/\d+/)
  }
  const privacy = await file('gizlilik.html')
  assert.match(privacy, /<h1[^>]*>Gizlilik ve çerezler/)
  assert.match(privacy, /rel="canonical" href="https:\/\/tadimetre.com\/gizlilik"/)
  const missing = await file('404.html')
  assert.match(missing, /name="robots" content="noindex,follow"/)
  assert.match(missing, /<h1[^>]*>Mekan bulunamadı/)
})

test('the static build keeps the venue and admin fallback independent of the homepage', async () => {
  const shell = await file('app.html')
  assert.match(shell, /<div id="root"><\/div>/)
  assert.doesNotMatch(shell, /id="initial-page"|rel="canonical"/)
  assert.match(await file('robots.txt'), /Sitemap: https:\/\/tadimetre.com\/sitemap.xml/)
  const files = await readdir(new URL('../dist/', import.meta.url))
  assert.ok(!files.includes('server'))
  assert.ok(!files.includes('sitemap.xml'))
})

test('admin documents carry noindex independently of Render headers', async () => {
  const admin = await file('admin.html')
  assert.match(admin, /name="robots" content="noindex,nofollow"/)
  assert.doesNotMatch(admin, /rel="canonical"|id="initial-page"/)
  assert.doesNotMatch(await file('app.html'), /noindex/)
})

test('the static build starts public data before the main bundle and keeps the loading footer below the viewport', async () => {
  const home = await file('index.html')
  const shell = await file('app.html')
  const app = home.match(/<script type="module" [^>]*src="([^"]+)"/)[1]
  const css = home.match(/<link rel="stylesheet" [^>]*href="([^"]+)"/)[1]
  assert.ok(home.indexOf('id="public-data"') >= 0 && home.indexOf('id="public-data"') < home.indexOf(app))
  assert.match(shell, /id="public-data"/)
  assert.doesNotMatch(await file('admin.html'), /id="public-data"/)
  assert.match(await file(css.slice(1)), /\.detail-loading\{[^}]*min-block-size:100svh/)
})

test('the first managed image is discovered from the public response with a matching responsive preload', async () => {
  const script = (await file('app.html')).match(/<script id="public-data">([\s\S]*?)<\/script>/)[1]
  const requests = []
  const links = []
  const window = {}
  const photo = { url: '/api/v1/places/2/photos/3' }
  runInNewContext(script, {
    location: { pathname: '/mekanlar/2', search: '?offset=12' },
    window,
    fetch: async url => {
      requests.push(url)
      return Response.json({ place: { photos: [photo] }, reviews: [] })
    },
    document: { createElement: () => ({ imageSrcset: '' }), head: { append: node => links.push(node) } },
  })
  await window.tadimetreInitialRequest.response
  await new Promise(resolve => setImmediate(resolve))
  globalThis.window = window
  try {
    const data = await getVenuePage(2, new AbortController().signal)
    assert.equal(data.place.photos[0].url, photo.url)
    assert.equal(window.tadimetreInitialRequest, undefined)
  } finally {
    delete globalThis.window
  }
  assert.deepEqual(requests, ['/api/v1/places/2/page'])
  assert.equal(links.length, 1)
  assert.equal(links[0].fetchPriority, 'high')
  assert.match(links[0].imageSrcset, /width=640 640w/)
  assert.match(links[0].imageSizes, /65\.5vw/)
})
