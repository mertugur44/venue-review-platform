/// <reference types="vite/client" />

export type AnalyticsConsent = 'granted' | 'denied' | null
export type AnalyticsPage = 'home' | 'venue' | 'privacy' | 'not-found'
type AnalyticsEvent = 'venue_view' | 'filter_use' | 'assistant_question' | 'venue_compare'

const pages: Record<AnalyticsPage, [path: string, title: string]> = {
  home: ['/', 'Tadimetre'],
  venue: ['/mekanlar/detay', 'Mekan detayı · Tadimetre'],
  privacy: ['/gizlilik', 'Gizlilik ve çerezler · Tadimetre'],
  'not-found': ['/sayfa-bulunamadi', 'Sayfa bulunamadı · Tadimetre'],
}
const consentKey = 'tadimetre-analytics-consent'
const cookiePrefix = 'tadimetre'
const commonUtmValues: Record<string, string[]> = {
  utm_source: ['google', 'bing', 'linkedin', 'instagram', 'facebook', 'tiktok', 'youtube', 'newsletter', 'reddit', 'x', 'twitter'],
  utm_medium: ['organic', 'social', 'email', 'referral', 'cpc', 'paid', 'paid_social', 'display', 'banner', 'qr', 'print'],
}

export function isAdminPath(path: string) {
  return path === '/admin' || path.startsWith('/admin/')
}

function readConsent(): AnalyticsConsent {
  try {
    const value = window.localStorage.getItem(consentKey)
    return value === 'granted' || value === 'denied' ? value : null
  } catch {
    return null
  }
}

function externalReferrer() {
  try {
    const referrer = new URL(document.referrer)
    const hostname = referrer.hostname.replace(/^www\./, '')
    if (
      (referrer.protocol === 'https:' || referrer.protocol === 'http:') &&
      /^[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}$/i.test(hostname) &&
      hostname !== window.location.hostname.replace(/^www\./, '')
    ) return referrer.protocol + '//' + hostname
  } catch {
    // Direct visits can have an empty referrer.
  }
  return ''
}

function approvedUtm(search: string, configuredUtm: string) {
  let extraValues: unknown
  try {
    extraValues = JSON.parse(configuredUtm)
  } catch {
    extraValues = null
  }

  // Only exact matches against public campaign values can cross the analytics boundary.
  const approved = new URLSearchParams()
  for (const [key, value] of new URLSearchParams(search)) {
    if (!/^utm_[a-z_]+$/.test(key) || approved.has(key) || !/^[a-z0-9][a-z0-9_-]{0,79}$/i.test(value)) continue
    const extra = extraValues && typeof extraValues === 'object' && Object.hasOwn(extraValues, key)
      ? (extraValues as Record<string, unknown>)[key]
      : undefined
    if (commonUtmValues[key]?.includes(value.toLowerCase())) approved.set(key, value.toLowerCase())
    else if (Array.isArray(extra) && extra.includes(value)) approved.set(key, value)
  }
  return approved.toString()
}

function clearAnalyticsCookies(id: string) {
  const stream = id.slice(2)
  const analyticsCookies = new Set(['_ga', '_ga_' + stream, cookiePrefix + '_ga', cookiePrefix + '_ga_' + stream])
  for (const cookie of document.cookie.split(';')) {
    const name = cookie.trim().split('=', 1)[0]
    if (analyticsCookies.has(name)) document.cookie = name + '=; Max-Age=0; Path=/'
  }
}

type PageContext = { page_location: string; page_title: string; page_referrer: string }
declare global {
  interface Window {
    dataLayer?: IArguments[]
    [key: `ga-disable-${string}`]: boolean | undefined
  }
}

export function createAnalytics(rawId = '', configuredUtm = '', manualMeasurement = false) {
  const id = rawId.trim()
  const enabled = manualMeasurement && /^G-[A-Z0-9]+$/.test(id)
  let consent = enabled ? readConsent() : null
  let publicPage: AnalyticsPage | null = null
  let location = ''
  let viewEmitted = false
  let campaign = ''
  let referrer = ''
  let attributionSent = false
  let attributionRead = false
  let script: HTMLScriptElement | undefined
  let loaded = false
  let context: PageContext | undefined
  const pending: Array<[AnalyticsEvent | 'page_view', PageContext]> = []

  const canSend = () => enabled && consent === 'granted' && publicPage !== null && !isAdminPath(window.location.pathname)
  const getConsent = () => consent

  function tag(..._args: unknown[]) {
    const layer = window.dataLayer ?? (window.dataLayer = [])
    layer.push(arguments)
  }

  function send(name: AnalyticsEvent | 'page_view', page: PageContext) {
    if (name === 'page_view') {
      attributionSent = true
      tag('set', page)
    }
    tag('event', name, { ...page, send_to: id })
  }

  function pause() {
    if (!enabled) return
    window[`ga-disable-${id}`] = true
    if (!loaded && script) {
      script.remove()
      script = undefined
      if (pending.some(([name]) => name === 'page_view')) viewEmitted = false
      pending.length = 0
    }
  }

  function load() {
    if (script) return
    const element = document.createElement('script')
    script = element
    element.async = true
    element.referrerPolicy = 'strict-origin-when-cross-origin'
    element.src = 'https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(id)
    element.onload = () => {
      if (script !== element || !canSend() || !context) return
      loaded = true
      tag('consent', 'default', {
        analytics_storage: 'granted',
        ad_storage: 'denied',
        ad_user_data: 'denied',
        ad_personalization: 'denied',
      })
      tag('set', {
        ...(pending[0]?.[1] ?? context),
        cookie_domain: 'none',
        cookie_path: '/',
        cookie_prefix: cookiePrefix,
      })
      tag('set', 'send_page_view', false)
      tag('js', new Date())
      // Also disable Enhanced Measurement in the GA4 web stream before publishing.
      tag('config', id, {
        send_page_view: false,
        allow_google_signals: false,
        allow_ad_personalization_signals: false,
      })
      for (const [name, page] of pending.splice(0)) send(name, page)
    }
    element.onerror = () => {
      if (script !== element) return
      element.remove()
      script = undefined
      viewEmitted = false
      pending.length = 0
    }
    document.head.append(element)
  }

  function measure() {
    if (!canSend() || publicPage === null) return
    window[`ga-disable-${id}`] = false
    if (viewEmitted) return
    const [path, title] = pages[publicPage]
    const landingView = !attributionSent && pending.length === 0
    context = {
      page_location: window.location.origin + path + (landingView && campaign ? '?' + campaign : ''),
      page_title: title,
      page_referrer: landingView ? referrer : '',
    }
    viewEmitted = true
    if (loaded) send('page_view', context)
    else pending.push(['page_view', context])
    load()
  }

  function sync(nextLocation: string, page: AnalyticsPage | null) {
    if (!enabled) return
    publicPage = page
    if (page && !attributionRead) {
      attributionRead = true
      campaign = approvedUtm(window.location.search, configuredUtm)
      referrer = externalReferrer()
    }
    if (location !== nextLocation) {
      location = nextLocation
      viewEmitted = false
    }
    if (canSend()) measure()
    else pause()
  }

  function applyConsent(next: AnalyticsConsent) {
    consent = next
    if (canSend()) measure()
    else {
      pause()
      if (consent !== 'granted') {
        clearAnalyticsCookies(id)
      }
    }
  }

  function setConsent(next: NonNullable<AnalyticsConsent>) {
    if (!enabled) return
    applyConsent(next)
    try {
      window.localStorage.setItem(consentKey, next)
    } catch {
      // Keep the choice for this visit when storage is unavailable.
    }
  }

  function subscribe(onChange: () => void) {
    if (!enabled) return () => {}
    function onStorage(event: StorageEvent) {
      if (event.key !== consentKey && event.key !== null) return
      applyConsent(readConsent())
      onChange()
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }

  function track(name: AnalyticsEvent) {
    if (!canSend() || !context) return
    if (loaded) send(name, context)
    else if (script) pending.push([name, context])
  }

  return { enabled, getConsent, setConsent, subscribe, sync, track }
}

export const analytics = createAnalytics(
  import.meta.env?.VITE_GA_MEASUREMENT_ID,
  import.meta.env?.VITE_GA_PUBLIC_UTM_VALUES,
  import.meta.env?.VITE_GA_MANUAL_MEASUREMENT === 'true',
)
