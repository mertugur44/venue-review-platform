import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ApiError, filterOptions, getVenuePage, requestJson } from '../src/api.ts'
import './source-loader.mjs'

const { catalogueRoute, routeFor } = await import('../src/routes.ts')
const { checkAdminSession, getAdminPlaces, sessionExpiredEvent } = await import('../src/admin-api.ts')

test('catalogue filters normalize Turkish city names and reject invalid scores and offsets', () => {
  const route = catalogueRoute('?city=İstanbul&min_taste_score=4.5&min_price_score=0&offset=9999999999')
  assert.deepEqual(route.filters, { city: 'İstanbul', min_taste_score: '4.5' })
  assert.equal(route.offset, 0)
  assert.equal(routeFor('/mekanlar/2147483648').page, 'not-found')
  assert.equal(routeFor('/mekanlar/2?offset=12').placeId, 2)
  const options = filterOptions([
    { city: 'İstanbul', district: 'Moda', category: 'cafe' },
    { city: 'istanbul', district: 'Kadıköy', category: 'Cafe' },
  ])
  assert.deepEqual(options.cities, ['İstanbul'])
  assert.deepEqual(options.categories, ['Cafe'])
  assert.deepEqual([...options.districts.get('istanbul')], ['Moda', 'Kadıköy'])
})

test('a failed preload is consumed once and a fresh request keeps its abort signal', async t => {
  const signal = new AbortController().signal
  const url = '/api/v1/places/2/page'
  globalThis.window = { tadimetreInitialRequest: { url, response: Promise.resolve(undefined) } }
  t.after(() => { delete globalThis.window })
  const fetch = t.mock.method(globalThis, 'fetch', async (path, init) => {
    assert.equal(path, url)
    assert.equal(init.signal, signal)
    assert.equal(init.headers.get('Accept'), 'application/json')
    return Response.json({ place: { id: 2 }, reviews: [] })
  })
  assert.equal((await getVenuePage(2, signal)).place.id, 2)
  assert.equal(fetch.mock.callCount(), 1)
  assert.equal(window.tadimetreInitialRequest, undefined)
})

test('HTTP errors preserve retry timing and tolerate a non-JSON upstream failure', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json(
    { detail: 'Too many requests' }, { status: 429, headers: { 'Retry-After': '30' } },
  ))
  await assert.rejects(requestJson('/test', {}), error =>
    error instanceof ApiError && error.status === 429 && error.retryAfter === '30' &&
    error.data.detail === 'Too many requests')
  fetch.mock.mockImplementation(async () => new Response('Unavailable', { status: 503 }))
  await assert.rejects(requestJson('/test', {}), error =>
    error instanceof ApiError && error.status === 503 && error.data === undefined)
})

test('aborting a request propagates cancellation without retrying', async t => {
  const signal = AbortSignal.abort()
  const fetch = t.mock.method(globalThis, 'fetch', async (url, init) => {
    init.signal.throwIfAborted()
  })
  await assert.rejects(getVenuePage(2, signal), { name: 'AbortError' })
  assert.equal(fetch.mock.callCount(), 1)
})

test('aborting cancels a never-resolving public-data preload immediately', async t => {
  const controller = new AbortController()
  const url = '/api/v1/places/2/page'
  let preloadAborted = false
  globalThis.window = {
    tadimetreInitialRequest: {
      url,
      response: new Promise(() => {}),
      abort: () => { preloadAborted = true },
    },
  }
  t.after(() => { delete globalThis.window })
  const fetch = t.mock.method(globalThis, 'fetch', async () => {
    throw new Error('fetch should not be called after abort')
  })
  const pending = getVenuePage(2, controller.signal)
  setTimeout(() => controller.abort(), 10)
  await assert.rejects(pending, { name: 'AbortError' })
  assert.equal(preloadAborted, true)
  assert.equal(fetch.mock.callCount(), 0)
  assert.equal(window.tadimetreInitialRequest, undefined)
})

test('aborting cancels requestJson while reading a stalled response body stream', async t => {
  const controller = new AbortController()
  const stalledBody = new ReadableStream({ start() {} })
  const response = new Response(stalledBody, { status: 200, headers: { 'Content-Type': 'application/json' } })
  let preloadAborted = false
  const url = '/api/v1/places/2/page'
  globalThis.window = {
    tadimetreInitialRequest: {
      url,
      response: Promise.resolve(response),
      abort: () => { preloadAborted = true },
    },
  }
  t.after(() => { delete globalThis.window })
  const pending = getVenuePage(2, controller.signal)
  setTimeout(() => controller.abort(), 10)
  await assert.rejects(pending, { name: 'AbortError' })
  assert.equal(preloadAborted, true)
})

test('an expired admin session notifies the UI only for protected operations', async t => {
  globalThis.window = new EventTarget()
  t.after(() => { delete globalThis.window })
  const signal = new AbortController().signal
  const events = []
  window.addEventListener(sessionExpiredEvent, event => events.push(event.type))
  t.mock.method(globalThis, 'fetch', async () => Response.json({ detail: 'Unauthorized' }, { status: 401 }))
  await assert.rejects(checkAdminSession(signal), { status: 401 })
  assert.deepEqual(events, [])
  await assert.rejects(getAdminPlaces(0, signal), { status: 401 })
  assert.deepEqual(events, [sessionExpiredEvent])
})
