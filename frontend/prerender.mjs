import { readFile, writeFile } from 'node:fs/promises'
import { photoLayout, renderStaticPages } from './dist-ssr/entry-server.js'

const dist = new URL('./dist/', import.meta.url)
const template = await readFile(new URL('index.html', dist), 'utf8')
const bootstrap = (await readFile(new URL('./public-data.js', import.meta.url), 'utf8'))
  .replace('PHOTO_LAYOUT', JSON.stringify(photoLayout))
for (const [name, html] of Object.entries(renderStaticPages(template))) {
  const page = name === 'index.html' || name === 'app.html'
    ? html.replace('<script type="module"', () => '<script id="public-data">' + bootstrap + '</script><script type="module"')
    : html
  await writeFile(new URL(name, dist), page)
}
