// Builds every app icon from one drawing (the glass vial of a spirit level).
//   npm run icons
// Writes src/app/icon.svg, src/app/apple-icon.png and public/icons/*.png.
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { Resvg } from '@resvg/resvg-js'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')

const C = {
  bgTop: '#161E1B',
  bgBottom: '#090C0B',
  glow: '#7CF0C0',
  creamTop: '#F7F3EB',
  creamBottom: '#D8D1C3',
  mint: '#93F7CF',
  mintLight: '#E4FFF4',
  mintDeep: '#36BE89',
  tick: '#8E9A94',
}

const n = (x) => Number(x.toFixed(1))

const DEFS = `
<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${C.bgTop}"/><stop offset="1" stop-color="${C.bgBottom}"/></linearGradient>
<radialGradient id="glow" cx=".5" cy=".42" r=".6"><stop offset="0" stop-color="${C.glow}" stop-opacity=".10"/><stop offset="1" stop-color="${C.glow}" stop-opacity="0"/></radialGradient>
<linearGradient id="cream" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${C.creamTop}"/><stop offset="1" stop-color="${C.creamBottom}"/></linearGradient>
<linearGradient id="glass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#050807"/><stop offset=".55" stop-color="#0D1513"/><stop offset="1" stop-color="#16231F"/></linearGradient>
<radialGradient id="bub" cx=".38" cy=".3" r=".8"><stop offset="0" stop-color="${C.mintLight}"/><stop offset=".35" stop-color="${C.mint}"/><stop offset="1" stop-color="${C.mintDeep}"/></radialGradient>
<filter id="sh" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="16" stdDeviation="18" flood-color="#000" flood-opacity=".5"/></filter>
<filter id="blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="14"/></filter>`

// The vial: cream rim, dark glass tube, two level ticks, a lit mint bubble dead center.
function vial({ cx = 512, cy = 512, w = 700, h = 236, rim = 34 } = {}) {
  const x = cx - w / 2
  const y = cy - h / 2
  const brx = h * 0.62
  const bry = h * 0.33
  const by = cy - h * 0.04
  const gap = brx + h * 0.26
  const ticks = [-1, 1]
    .map(
      (s) =>
        `<line x1="${n(cx + s * gap)}" y1="${n(y + h * 0.2)}" x2="${n(cx + s * gap)}" y2="${n(y + h * 0.8)}" stroke="${C.tick}" stroke-width="${n(h * 0.085)}" stroke-linecap="round"/>`,
    )
    .join('')
  return `<g filter="url(#sh)">
<rect x="${n(x - rim)}" y="${n(y - rim)}" width="${n(w + 2 * rim)}" height="${n(h + 2 * rim)}" rx="${n(h / 2 + rim)}" fill="url(#cream)"/>
<rect x="${n(x)}" y="${n(y)}" width="${w}" height="${h}" rx="${h / 2}" fill="url(#glass)"/>
<rect x="${n(x)}" y="${n(y)}" width="${w}" height="${h}" rx="${h / 2}" fill="${C.mint}" fill-opacity=".05"/>
${ticks}
<ellipse cx="${cx}" cy="${n(by)}" rx="${n(brx * 1.25)}" ry="${n(bry * 1.4)}" fill="${C.mint}" opacity=".35" filter="url(#blur)"/>
<ellipse cx="${cx}" cy="${n(by)}" rx="${n(brx)}" ry="${n(bry)}" fill="url(#bub)"/>
<ellipse cx="${n(cx - brx * 0.32)}" cy="${n(by - bry * 0.42)}" rx="${n(brx * 0.36)}" ry="${n(bry * 0.2)}" fill="#fff" fill-opacity=".7"/>
<line x1="${n(x + h * 0.5)}" y1="${n(y + h * 0.16)}" x2="${n(x + w - h * 0.5)}" y2="${n(y + h * 0.16)}" stroke="#fff" stroke-opacity=".10" stroke-width="${n(h * 0.06)}" stroke-linecap="round"/>
<rect x="${n(x)}" y="${n(y)}" width="${w}" height="${h}" rx="${h / 2}" fill="none" stroke="#000" stroke-opacity=".35" stroke-width="6"/>
</g>`
}

// radius 224 = rounded tile (favicon, "any" icons); 0 = full bleed (iOS / maskable crop it themselves).
function tile({ radius, scale = 1 }) {
  const inner = radius > 0 ? radius - 3 : 0
  const hairline =
    radius > 0
      ? `<rect x="3" y="3" width="1018" height="1018" rx="${inner}" fill="none" stroke="#fff" stroke-opacity=".06" stroke-width="6"/>`
      : ''
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><defs>${DEFS}</defs>
<rect width="1024" height="1024" rx="${radius}" fill="url(#bg)"/>
<rect width="1024" height="1024" rx="${radius}" fill="url(#glow)"/>
${hairline}
<g transform="translate(512 512) scale(${scale}) translate(-512 -512)">${vial()}</g>
</svg>`
}

// Android status-bar badge: only the alpha channel is used, so draw a flat white silhouette.
function badge() {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">
<rect x="8" y="30" width="80" height="36" rx="18" fill="none" stroke="#fff" stroke-width="7"/>
<ellipse cx="48" cy="48" rx="13" ry="8" fill="#fff"/>
<line x1="28" y1="41" x2="28" y2="55" stroke="#fff" stroke-width="4" stroke-linecap="round"/>
<line x1="68" y1="41" x2="68" y2="55" stroke="#fff" stroke-width="4" stroke-linecap="round"/>
</svg>`
}

function png(svg, size) {
  return new Resvg(svg, { fitTo: { mode: 'width', value: size } }).render().asPng()
}

function write(rel, data) {
  const path = join(ROOT, rel)
  mkdirSync(dirname(path), { recursive: true })
  writeFileSync(path, data)
  console.log(`wrote ${rel}`)
}

const rounded = tile({ radius: 224 })
const square = tile({ radius: 0 })
// Maskable safe zone is a centered circle of radius 410; the pill tips reach 384, so 0.9 leaves margin.
const maskable = tile({ radius: 0, scale: 0.9 })

write('src/app/icon.svg', rounded)
write('src/app/apple-icon.png', png(square, 180))
write('public/icons/icon-192.png', png(rounded, 192))
write('public/icons/icon-512.png', png(rounded, 512))
write('public/icons/maskable-512.png', png(maskable, 512))
write('public/icons/badge-96.png', png(badge(), 96))
