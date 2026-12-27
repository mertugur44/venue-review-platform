// The first public request runs while the browser is still downloading the app.
// The client consumes the same response once. Filtered lists use the normal router.
(() => {
  const { pathname, search } = location
  const venue = /^\/mekanlar\/([1-9]\d*)\/?$/.exec(pathname)
  let url
  if (pathname === '/' && !search) url = '/api/v1/places/catalogue?limit=13&offset=0'
  else if (venue && Number(venue[1]) <= 2147483647) url = '/api/v1/places/' + venue[1] + '/page'
  if (!url) return
  const layout = PHOTO_LAYOUT
  const response = fetch(url, { headers: { Accept: 'application/json' } }).catch(() => undefined)
  window.tadimetreInitialRequest = { url, response }
  response.then(async result => {
    if (!result?.ok || !window.tadimetreInitialRequest) return
    const data = await result.clone().json()
    if (!window.tadimetreInitialRequest) return
    const place = venue ? data.place : data.items?.[0]
    const src = place?.photos?.find(photo => photo.url)?.url
    if (!/^\/api\/v1\/places\/\d+\/photos\/\d+$/.test(src)) return
    const link = document.createElement('link')
    if (!('imageSrcset' in link)) return
    link.rel = 'preload'
    link.as = 'image'
    link.fetchPriority = 'high'
    link.imageSizes = (venue ? layout.gallery : layout.card).sizes
    link.imageSrcset = layout.widths.map(width => src + '?width=' + width + ' ' + width + 'w').join(', ')
    document.head.append(link)
  }).catch(() => {
    // The normal request handler is responsible for API and JSON errors.
  })
})()
