import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { createAnalytics } from '../src/analytics.ts'

afterEach(() => {
  delete globalThis.document
  delete globalThis.window
})

function setup({ id = 'G-TEST123', consent, path = '/?q=secret', manualMeasurement = true } = {}) {
  const scripts = []
  const deletedCookies = []
  const storage = new Map(consent ? [['tadimetre-analytics-consent', consent]] : [])
  const site = new URL(path, 'https://tadimetre.example')
  globalThis.window = {
    location: site,
    localStorage: { getItem: (key) => storage.get(key), setItem: (key, value) => storage.set(key, value) },
  }
  globalThis.document = {
    referrer: 'https://www.linkedin.com/private?email=secret#fragment',
    head: { append: (script) => scripts.push(script) },
    createElement: () => ({ remove() {} }),
    get cookie() { return 'tadimetre_ga=1; tadimetre_ga_TEST123=2; session=3; _ga=4; _ga_TEST123=5; _ga_OTHER=6' },
    set cookie(value) { deletedCookies.push(value) },
  }
  const analytics = createAnalytics(id, '{"utm_campaign":["spring"]}', manualMeasurement)
  const commands = () => (window.dataLayer ?? []).map((args) => Array.from(args))
  const events = () => commands().filter(([command]) => command === 'event')
  return { analytics, commands, deletedCookies, events, scripts, site, storage }
}

test('requires a GA ID, explicit consent and a public route', () => {
  const { analytics, scripts, site } = setup()
  analytics.sync('/?q=secret', 'home')
  analytics.setConsent('denied')
  analytics.track('filter_use')
  assert.equal(scripts.length, 0)
  site.pathname = '/admin/login'
  analytics.sync('/admin/login', null)
  analytics.setConsent('granted')
  assert.equal(scripts.length, 0)
  const disabled = setup({ id: '', consent: 'granted' })
  disabled.analytics.sync('/', 'home')
  assert.equal(disabled.scripts.length, 0)

  const unverifiedStream = setup({ manualMeasurement: false, consent: 'granted' })
  unverifiedStream.analytics.sync('/', 'home')
  assert.equal(unverifiedStream.scripts.length, 0)
})

test('tracks each visit once and sends only public attribution and fixed page context', () => {
  const { analytics, commands, events, scripts, site } = setup({
    consent: 'granted',
    path: '/?q=secret&utm_source=linkedin&utm_medium=Social&utm_campaign=spring&utm_term=private%40example.test&other=private#private',
  })
  const landing = site.pathname + site.search
  analytics.sync(landing, 'home')
  analytics.sync(landing, 'home')
  scripts[0].onload()
  analytics.track('filter_use', 'private question')
  site.pathname = '/mekanlar/42'
  analytics.sync('/mekanlar/42?q=secret', 'venue')
  analytics.track('venue_view')
  analytics.track('assistant_question')
  analytics.track('venue_compare')
  site.pathname = '/'
  site.search = '?q=second'
  analytics.sync('/?q=second', 'home')
  analytics.sync('/?q=second', 'home')
  assert.deepEqual(events().map(([, name]) => name), [
    'page_view', 'filter_use', 'page_view', 'venue_view', 'assistant_question', 'venue_compare', 'page_view',
  ])
  assert.deepEqual(events()[0][2], {
    page_location: 'https://tadimetre.example/?utm_source=linkedin&utm_medium=social&utm_campaign=spring',
    page_referrer: 'https://linkedin.com', page_title: 'Tadimetre', send_to: 'G-TEST123',
  })
  assert.equal(events()[2][2].page_location, 'https://tadimetre.example/mekanlar/detay')
  assert.doesNotMatch(JSON.stringify(commands()), /secret|private|second|\/42/)
  const recorded = commands()
  const initialization = recorded.findIndex(([command]) => command === 'js')
  assert.deepEqual(recorded[initialization - 1], ['set', 'send_page_view', false])
  const config = recorded.find(([command]) => command === 'config')[2]
  assert.equal(config.send_page_view, false)
  assert.equal(config.allow_google_signals, false)
})

test('revocation disables GA, drops pending events and clears only its cookies', () => {
  const { analytics, deletedCookies, events, scripts, storage } = setup({ consent: 'granted' })
  analytics.sync('/?q=secret', 'home')
  analytics.track('filter_use')
  analytics.setConsent('denied')
  scripts[0].onload()
  analytics.track('venue_view')
  assert.deepEqual(events(), [])
  assert.equal(window['ga-disable-G-TEST123'], true)
  assert.equal(storage.get('tadimetre-analytics-consent'), 'denied')
  assert.deepEqual(deletedCookies, ['tadimetre_ga=; Max-Age=0; Path=/', 'tadimetre_ga_TEST123=; Max-Age=0; Path=/', '_ga=; Max-Age=0; Path=/', '_ga_TEST123=; Max-Age=0; Path=/'])
  analytics.setConsent('granted')
  scripts[1].onload()
  assert.deepEqual(events().map(([, name]) => name), ['page_view'])
  analytics.setConsent('denied')
  analytics.setConsent('granted')
  assert.equal(events().length, 1)
})

test('pauses on an admin visit and resumes on a new public visit', () => {
  const { analytics, events, scripts, site } = setup({ consent: 'granted' })
  analytics.sync('/?q=secret', 'home')
  scripts[0].onload()
  site.pathname = '/admin/places'
  analytics.track('assistant_question')
  analytics.sync('/admin/places', null)
  assert.equal(window['ga-disable-G-TEST123'], true)
  site.pathname = '/'
  site.search = ''
  analytics.sync('/', 'home')
  assert.equal(window['ga-disable-G-TEST123'], false)
  assert.deepEqual(events().map(([, name]) => name), ['page_view', 'page_view'])
})

test('a failed script load allows a retry without replaying queued interactions', () => {
  const { analytics, events, scripts } = setup({ consent: 'granted' })
  analytics.sync('/', 'home')
  analytics.track('filter_use')
  scripts[0].onerror()
  analytics.sync('/', 'home')
  scripts[0].onload()
  assert.deepEqual(events(), [])
  scripts[1].onload()
  assert.deepEqual(events().map(([, name]) => name), ['page_view'])
})

test('consent changes in another tab disable tracking and unsubscribe cleanly', () => {
  const { analytics, events, scripts, storage } = setup({ consent: 'granted' })
  const target = new EventTarget()
  window.addEventListener = target.addEventListener.bind(target)
  window.removeEventListener = target.removeEventListener.bind(target)
  const changes = []
  const unsubscribe = analytics.subscribe(() => changes.push(analytics.getConsent()))
  analytics.sync('/', 'home')
  scripts[0].onload()
  storage.delete('tadimetre-analytics-consent')
  target.dispatchEvent(Object.assign(new Event('storage'), { key: 'unrelated' }))
  assert.deepEqual(changes, [])
  target.dispatchEvent(Object.assign(new Event('storage'), { key: null }))
  analytics.track('filter_use')
  assert.equal(window['ga-disable-G-TEST123'], true)
  assert.deepEqual(events().map(([, name]) => name), ['page_view'])
  unsubscribe()
  target.dispatchEvent(Object.assign(new Event('storage'), { key: null }))
  assert.deepEqual(changes, [null])
})
