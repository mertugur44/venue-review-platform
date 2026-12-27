import { createServer, request as httpRequest } from 'node:http'
import { request as httpsRequest } from 'node:https'
import { readFileSync, readdirSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { brotliCompressSync, constants, gzipSync } from 'node:zlib'
import { renderPage, routeFor } from './dist-ssr/entry-server.js'

const template = readFileSync(new URL('./dist/app.html', import.meta.url), 'utf8')
  .replace(/<script id="public-data">[\s\S]*?<\/script>/, '')
const admin = readFileSync(new URL('./dist/admin.html', import.meta.url), 'utf8')
const robots = readFileSync(new URL('./dist/robots.txt', import.meta.url), 'utf8')
const types = {
  js: 'text/javascript', css: 'text/css', woff2: 'font/woff2', webp: 'image/webp', png: 'image/png',
}
const assets = new Map()
for (const path of ['/favicon.png', ...readdirSync(new URL('./dist/assets/', import.meta.url)).map(name => '/assets/' + name)]) {
  const type = types[path.split('.').pop()]
  if (!type) continue
  const body = readFileSync(new URL('./dist' + path, import.meta.url))
  const variants = { identity: body }
  if (type.startsWith('text/')) {
    variants.br = brotliCompressSync(body, { params: { [constants.BROTLI_PARAM_QUALITY]: 5 } })
    variants.gzip = gzipSync(body)
  }
  assets.set(path, { type, variants })
}

function encodingFor(req) {
  const accepted = (req.headers['accept-encoding'] || '').split(',').map(item => item.trim())
  for (const encoding of ['br', 'gzip']) {
    if (accepted.some(item => item.split(';')[0] === encoding && !/;\s*q=0(?:\.0+)?$/.test(item))) return encoding
  }
  return 'identity'
}

function send(req, res, status, type, content, variants) {
  res.statusCode = status
  res.setHeader('Content-Type', type)
  res.setHeader('Vary', 'Accept-Encoding')
  const raw = Buffer.isBuffer(content) ? content : Buffer.from(content)
  const encoding = raw.length > 1024 ? encodingFor(req) : 'identity'
  let body = raw
  if (variants) {
    body = variants[encoding] || raw
  } else if (encoding === 'br') {
    body = brotliCompressSync(raw, { params: { [constants.BROTLI_PARAM_QUALITY]: 4 } })
  } else if (encoding === 'gzip') {
    body = gzipSync(raw)
  }
  if (body !== raw) res.setHeader('Content-Encoding', encoding)
  res.setHeader('Content-Length', body.length)
  res.end(req.method === 'HEAD' ? undefined : body)
}

function unavailable(req, res) {
  if (res.headersSent) return res.destroy()
  res.setHeader('Retry-After', '60')
  res.setHeader('X-Robots-Tag', 'noindex')
  send(req, res, 503, 'text/plain; charset=utf-8', 'Hizmet geçici olarak kullanılamıyor.')
}

function proxy(req, res, backend, path) {
  const sendRequest = backend.protocol === 'https:' ? httpsRequest : httpRequest
  const headers = { ...req.headers, host: backend.host }
  delete headers.connection
  delete headers['proxy-authorization']
  const upstream = sendRequest(backend, { method: req.method, path, headers, timeout: 90000 }, response => {
    const headers = { ...response.headers }
    delete headers.connection
    delete headers['transfer-encoding']
    res.writeHead(response.statusCode, headers)
    response.pipe(res)
    response.on('error', () => res.destroy())
  })
  upstream.on('timeout', () => upstream.destroy())
  upstream.on('error', () => unavailable(req, res))
  res.on('close', () => upstream.destroy())
  req.on('error', () => upstream.destroy())
  req.pipe(upstream)
}

export function createSite(apiOrigin) {
  const backend = new URL(apiOrigin)
  if (!['http:', 'https:'].includes(backend.protocol) || backend.href !== backend.origin + '/') {
    throw new Error('API_PROXY_TARGET must be an HTTP(S) origin')
  }
  return createServer(async (req, res) => {
    res.setHeader('Cache-Control', 'no-store')
    res.setHeader('X-Content-Type-Options', 'nosniff')
    res.setHeader('X-Frame-Options', 'DENY')
    res.setHeader('Content-Security-Policy', "base-uri 'none'; frame-ancestors 'none'; object-src 'none'")
    res.setHeader('Referrer-Policy', 'strict-origin-when-cross-origin')
    try {
      if (!req.url.startsWith('/') || req.url.startsWith('//') || req.url.includes('\\')) {
        return send(req, res, 400, 'text/plain', 'Bad request')
      }
      const url = new URL(req.url, 'https://tadimetre.com')
      const path = url.pathname
      const location = path + url.search
      if (path.startsWith('/api/v1/')) {
        res.setHeader('X-Robots-Tag', 'noindex')
        return proxy(req, res, backend, location)
      }
      if (!['GET', 'HEAD'].includes(req.method)) {
        res.setHeader('Allow', 'GET, HEAD')
        return send(req, res, 405, 'text/plain', 'Method not allowed')
      }
      if (path === '/robots.txt') return send(req, res, 200, 'text/plain; charset=utf-8', robots)
      if (path === '/sitemap.xml') {
        const upstream = await fetch(backend.origin + '/api/v1/places/sitemap.xml', {
          signal: AbortSignal.timeout(10000), redirect: 'error',
        })
        if (!upstream.ok || !upstream.headers.get('content-type')?.startsWith('application/xml')) {
          return unavailable(req, res)
        }
        return send(req, res, 200, 'application/xml; charset=utf-8', await upstream.text())
      }
      const asset = assets.get(path)
      if (asset) {
        if (path.startsWith('/assets/')) res.setHeader('Cache-Control', 'public, max-age=31536000, immutable')
        return send(req, res, 200, asset.type, asset.variants.identity, asset.variants)
      }
      if (path.startsWith('/api/') || path.startsWith('/assets/') || path.startsWith('/server/') || path === '/index.html') {
        return send(req, res, 404, 'text/plain', 'Not found')
      }
      const { page } = routeFor(location)
      if (page === null) {
        res.setHeader('X-Robots-Tag', 'noindex, nofollow')
        return send(req, res, 200, 'text/html; charset=utf-8', admin)
      }
      if (path.endsWith('/') && (page === 'venue' || page === 'privacy')) {
        res.writeHead(301, { Location: path.slice(0, -1) + url.search })
        return res.end()
      }
      const result = await renderPage(template, location, backend.origin, AbortSignal.timeout(10000))
      if (result.status === 404) res.setHeader('X-Robots-Tag', 'noindex')
      send(req, res, result.status, 'text/html; charset=utf-8', result.html)
    } catch {
      unavailable(req, res)
    }
  })
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  createSite(process.env.API_PROXY_TARGET || 'http://127.0.0.1:8000').listen(Number(process.env.PORT || 3000), '0.0.0.0')
}
