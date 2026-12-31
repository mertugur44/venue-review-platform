// The first public request runs while the browser is still downloading the app.
// The client consumes the same response once and can abort it via the shared controller.
(() => {
  const { pathname, search } = location
  const venue = /^\/mekanlar\/([1-9]\d*)\/?$/.exec(pathname)
  let url
  if (pathname === '/' && !search) url = '/api/v1/places/catalogue?limit=13&offset=0'
  else if (venue && Number(venue[1]) <= 2147483647) url = '/api/v1/places/' + venue[1] + '/page'
  if (!url) return
  const layout = PHOTO_LAYOUT
  const controller = typeof AbortController === 'function' ? new AbortController() : undefined
  const response = fetch(url, {
    headers: { Accept: 'application/json' },
    signal: controller?.signal,
  }).catch(() => undefined)
  window.tadimetreInitialRequest = { url, response, abort: () => controller?.abort() }
  response.then(async result => {
    if (!result?.ok || !window.tadimetreInitialRequest) return
    const data = await result.clone().json()
    if (!window.tadimetreInitialRequest) return
    const place = venue ? data.place : data.items?.[0]
    const photo = place?.photos?.find(item => item.thumbnail_urls || item.url)
    if (!photo) return
    let srcset = ''
    if (photo.thumbnail_urls && typeof photo.thumbnail_urls === 'object') {
      const entries = Object.entries(photo.thumbnail_urls)
        .map(([w, u]) => [Number(w), typeof u === 'string' ? u.trim() : ''])
        .filter(([w, u]) => Number.isInteger(w) && w > 0 && (u.startsWith('https://') || u.startsWith('http://') || u.startsWith('/')))
        .sort((a, b) => a[0] - b[0])
      if (entries.length) srcset = entries.map(([w, u]) => u + ' ' + w + 'w').join(', ')
    }
    if (!srcset) {
      const src = photo.url
      if (!/^\/api\/v1\/places\/\d+\/photos\/\d+$/.test(src)) return
      srcset = layout.widths.map(width => src + '?width=' + width + ' ' + width + 'w').join(', ')
    }
    const existing = document.head.querySelector?.('link[data-cover-preload]')
    if (existing && existing.getAttribute?.('imagesrcset') === srcset) return
    const link = document.createElement('link')
    if (!('imageSrcset' in link)) return
    link.rel = 'preload'
    link.as = 'image'
    link.fetchPriority = 'high'
    link.imageSizes = (venue ? layout.gallery : layout.card).sizes
    link.imageSrcset = srcset
    document.head.append(link)
  }).catch(() => {
    // The normal request handler is responsible for API and JSON errors.
  })
})()
