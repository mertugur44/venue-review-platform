import { useEffect } from 'react'
import type { Place, PlacePage, PublishedEvaluation } from './api'
import { displayLabel } from './components'
import { catalogueRoute, pageSize } from './routes'

export const origin = 'https://tadimetre.com'
export interface Seo {
  title: string
  description: string
  canonical?: string
  noindex?: boolean
  nofollow?: boolean
  structured?: object
}

export const missingSeo: Seo = {
  title: 'Sayfa bulunamadı · Tadimetre',
  description: 'Bu adres geçersiz olabilir veya mekan artık yayınlanmıyor olabilir.',
  noindex: true,
}

export const adminSeo: Seo = {
  title: 'Mekan Yönetimi · Tadimetre',
  description: 'Tadimetre mekan yönetimi.',
  noindex: true,
  nofollow: true,
}

export const privacySeo: Seo = {
  title: 'Gizlilik ve çerezler · Tadimetre',
  description: 'Tadimetre’de analitik çerezler, veri kullanımı ve çerez tercihlerinizi nasıl değiştirebileceğiniz hakkında bilgi edinin.',
  canonical: origin + '/gizlilik',
}

export function homeSeo(search: string, data?: PlacePage): Seo {
  const { filters, offset } = catalogueRoute(search)
  const filtered = Object.keys(filters).length > 0
  const empty = offset > 0 && data?.items.length === 0
  const page = offset ? ' – Sayfa ' + (Math.floor(offset / pageSize) + 1) : ''
  const indexable = !filtered && !empty && offset % pageSize === 0
  return {
    title: (filtered ? 'Mekan arama sonuçları' : 'Mekan değerlendirmeleri') + page + ' | Tadimetre',
    description: 'İlçe ve kategoriye göre mekanları keşfedin, fotoğraflara ve ziyaret değerlendirmelerine göz atın.' +
      (offset ? ' Sonuçlar ' + (offset + 1) + '. mekandan başlıyor.' : ''),
    canonical: indexable ? origin + '/' + (offset ? '?offset=' + offset : '') : undefined,
    noindex: !indexable,
    structured: indexable && !offset ? { '@context': 'https://schema.org', '@type': 'WebSite', name: 'Tadimetre', url: origin + '/' } : undefined,
  }
}

export function reviewAuthor(reviews: PublishedEvaluation[], id: number) {
  return reviews.find(item => item.detail_path === '/mekanlar/' + id)?.reviewer_label?.trim()
}

export function venuePageSeo(
  state: { status: 'loading' } | { status: 'error'; error: unknown } | { status: 'success'; data: Place },
  reviews: PublishedEvaluation[],
): Seo {
  if (state.status === 'success') return venueSeo(state.data, reviewAuthor(reviews, state.data.id))
  if (state.status === 'error' && (state.error as { status?: number })?.status === 404) return missingSeo
  return {
    title: 'Mekan detayı · Tadimetre',
    description: 'Tadimetre mekan değerlendirmeleri.',
  }
}

export function venueSeo(place: Place, author?: string): Seo {
  const canonical = origin + '/mekanlar/' + place.id
  const district = displayLabel(place.district)
  const city = displayLabel(place.city)
  const location = district + ', ' + city
  const summary = place.short_review?.trim().replace(/\s+/g, ' ')
  const excerpt = summary && Array.from(summary).length > 145
    ? Array.from(summary).slice(0, 142).join('').replace(/\s+\S*$/, '') + '…'
    : summary
  const category = place.category.toLocaleLowerCase('tr-TR')
  const type = category === 'cafe' || category === 'kafe' ? 'CafeOrCoffeeShop'
    : ['pizza', 'hamburger', 'tavuk', 'restoran'].includes(category) ? 'Restaurant' : 'LocalBusiness'
  const images = place.photos.flatMap(photo => {
    if (!photo.url) return []
    try {
      const url = new URL(photo.url, origin)
      return ['http:', 'https:'].includes(url.protocol) ? [url.href] : []
    } catch {
      return []
    }
  })
  const review = author && author.length < 100 && summary ? {
    '@type': 'Review',
    author: { '@type': 'Person', name: author },
    reviewBody: place.short_review,
    reviewRating: { '@type': 'Rating', ratingValue: place.overall_rating, bestRating: 5, worstRating: 1 },
  } : undefined
  const fallback = displayLabel(place.category) + ' değerlendirmesi' + (images.length ? ' ve mekan fotoğrafları.' : '.')
  return {
    title: place.name + ' – ' + location + ' | Tadimetre',
    description: place.name + ' · ' + location + '. ' + (excerpt || fallback),
    canonical,
    structured: {
      '@context': 'https://schema.org', '@type': type, name: place.name, url: canonical,
      address: { '@type': 'PostalAddress', addressLocality: district, addressRegion: city },
      image: images.length ? images : undefined,
      review,
    },
  }
}

export function serialize(value: object) {
  return JSON.stringify(value).replace(/</g, '\\u003c')
}

export function applySeo(document: Document, { title, description, canonical, noindex, nofollow, structured }: Seo) {
  const json = structured && serialize(structured)
  document.title = title
  const meta = document.querySelector<HTMLMetaElement>('meta[name="description"]')
  if (meta) meta.content = description
  document.head.querySelectorAll('link[rel="canonical"], meta[name="robots"], script[type="application/ld+json"]')
    .forEach(node => node.remove())
  if (canonical) {
    const link = document.createElement('link')
    link.rel = 'canonical'
    link.href = canonical
    document.head.append(link)
  }
  if (noindex) {
    const robots = document.createElement('meta')
    robots.name = 'robots'
    robots.content = nofollow ? 'noindex,nofollow' : 'noindex,follow'
    document.head.append(robots)
  }
  if (json) {
    const script = document.createElement('script')
    script.type = 'application/ld+json'
    script.textContent = json
    document.head.append(script)
  }
}

export function useSeo({ title, description, canonical, noindex, nofollow, structured }: Seo) {
  const json = structured && serialize(structured)
  useEffect(() => {
    applySeo(document, { title, description, canonical, noindex, nofollow, structured })
  }, [title, description, canonical, noindex, nofollow, json])
}
