import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { test } from 'node:test'
import { ApiError, getPlaces, getVenuePage, getPlace, getPlaceReviews } from '../src/api.ts'
import './source-loader.mjs'

const {
  adminError, checkAdminSession, createAdminEditor, deleteAdminPlace, getAdminPlace,
  getVenueAccess, loginAdmin, logoutAdmin, reviewAdminPlace, saveAdminPlace,
} = await import('../src/admin-api.ts')

const { describeAssistantError, sendAssistantChat } = await import('../src/assistant-api.ts')

const origin = 'http://127.0.0.1:8765'
const signal = new AbortController().signal
const fields = {
  name: 'Sözleşme Kafe', city: 'İstanbul', district: 'Moda', address: 'Test Sokak',
  category: 'Cafe', last_visit_date: '2026-02', short_review: 'Bahçe',
  taste_score: 4, price_score: 3, location_score: 4, atmosphere_score: 5,
}

// Node has no browser cookie jar. Only replay the test session to the local admin API.
function connect(t) {
  assert.equal(process.env.TADIMETRE_TEST_API, origin, 'Start the isolated contract server first')
  const send = globalThis.fetch
  let cookie
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    assert.ok(path.startsWith('/api/v1/'))
    const headers = new Headers(options.headers)
    if (cookie && path.startsWith('/api/v1/admin/')) headers.set('Cookie', cookie)
    const response = await send(origin + path, { ...options, headers, redirect: 'error' })
    const session = response.headers.get('set-cookie')
    if (session) cookie = session.split(';')[0]
    return response
  })
  globalThis.window = new EventTarget()
  t.after(() => { delete globalThis.window })
}

test('FastAPI accepts the admin client multipart save and returns compatible catalogue and detail data', async t => {
  connect(t)
  await loginAdmin('contract-admin', 'contract-test-password')
  assert.equal((await getVenueAccess(signal)).role, 'admin')
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64')
  const place = await saveAdminPlace(undefined, fields, [{ upload_index: 0, caption: 'Bahçe' }], [
    new File([png], 'cover.png', { type: 'image/png' }),
  ])
  assert.equal(place.status, 'published')
  assert.equal(place.rating, 4)
  const page = await getVenuePage(place.id, signal)
  assert.equal(page.place.photos[0].caption, 'Bahçe')
  assert.deepEqual(page.place, await getPlace(place.id, signal))
  assert.deepEqual(page.reviews, (await getPlaceReviews(place.id, signal)).reviews)
  const list = await getPlaces({ city: 'istanbul', min_taste_score: '4' }, 13, 0, signal)
  assert.deepEqual(list.items.map(item => item.id), [place.id])
  assert.equal((await getPlaces({ min_taste_score: '4.5' }, 13, 0, signal)).items.length, 0)
  const photos = [{ photo_id: place.photos[0].id }]
  const updated = await saveAdminPlace(place, { ...fields, short_review: 'Yeni yorum' }, photos, [])
  assert.notEqual(updated.updated_at, place.updated_at)
  await assert.rejects(saveAdminPlace(place, fields, photos, []), error =>
    error.status === 409 && adminError(error, '').includes('yenileyin'))
  assert.equal((await getAdminPlace(place.id, signal)).short_review, 'Yeni yorum')
  await assert.rejects(saveAdminPlace(undefined, { ...fields, taste_score: 7 }, [], []), error =>
    error.status === 422 && adminError(error, '').includes('Lezzet'))
  await deleteAdminPlace(place.id)
  await assert.rejects(getVenuePage(place.id, signal), { status: 404 })
  await logoutAdmin()
  await assert.rejects(checkAdminSession(signal), { status: 401 })
})

test('FastAPI distinguishes editor access, forbidden approval and publication by an admin', async t => {
  connect(t)
  await loginAdmin('contract-admin', 'contract-test-password')
  const editor = await createAdminEditor('Editor', `${randomUUID()}@example.com`, 'contract-editor-password')
  await logoutAdmin()
  await loginAdmin(editor.email, 'contract-editor-password')
  assert.deepEqual(await getVenueAccess(signal), { role: 'editor' })
  const draft = await saveAdminPlace(undefined, { ...fields, status: 'draft' }, [], [])
  await assert.rejects(getVenuePage(draft.id, signal), error => error instanceof ApiError && error.status === 404)
  const submitted = await reviewAdminPlace(draft, 'submit')
  assert.equal(submitted.status, 'pending_review')
  await assert.rejects(reviewAdminPlace(submitted, 'approve'), { status: 403 })
  await logoutAdmin()
  await loginAdmin('contract-admin', 'contract-test-password')
  const approved = await reviewAdminPlace(submitted, 'approve')
  assert.equal(approved.status, 'published')
  assert.equal((await getVenuePage(draft.id, signal)).place.id, draft.id)
  await deleteAdminPlace(draft.id)
  await logoutAdmin()
})

test('the assistant client handles an unconfigured model as temporary unavailability', async t => {
  connect(t)
  await assert.rejects(sendAssistantChat('Kafe öner', [], signal), error => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.status, 503)
    assert.equal(error.data.error.code, 'assistant_unavailable')
    assert.match(describeAssistantError(error).message, /Taksi Durağı.*tekrar dene/)
    return true
  })
})
