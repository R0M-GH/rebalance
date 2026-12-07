/**
 * The app icon's spirit level, live. Like a real level, the bubble floats to the high end.
 *
 * - Leveraged mix (trend up, 2.5x): right end raised, bubble right, mint.
 * - VOO (defensive, 1x): left end raised, bubble left, cool blue.
 * - Each close toward a switch eases the tilt back toward level and the bubble toward centre;
 *   at `confirm` closes the rule flips and the level tips the other way.
 * - No `riskOn` (login, empty state): dead level, mint, like the icon.
 */

const TRAVEL = 118
const MAX_TILT_DEG = 6
const CX = 260
const CY = 88

const PALETTES = {
  mint: { id: 'vial-bub-mint', light: '#E4FFF4', mid: '#93F7CF', deep: '#36BE89' },
  cool: { id: 'vial-bub-cool', light: '#F1F6FF', mid: '#A9C8FF', deep: '#5A86D6' },
} as const

type VialProps = { pending: number; confirm: number; riskOn?: boolean; className?: string }

function describe(pending: number, confirm: number, riskOn?: boolean): string {
  if (riskOn === undefined) return 'Level'
  const side = riskOn ? 'Tilted up: holding the leveraged mix' : 'Tilted down: holding VOO'
  return pending ? `${side}, ${pending} of ${confirm} closes toward a switch` : side
}

export function Vial({ pending, confirm, riskOn, className = '' }: VialProps) {
  const dir = riskOn === undefined ? 0 : riskOn ? 1 : -1
  const ease = 1 - (confirm > 0 ? Math.min(pending / confirm, 1) : 0)
  const offset = dir * TRAVEL * ease
  // SVG rotate() is clockwise, so raising the right end is a negative angle.
  const angle = -dir * MAX_TILT_DEG * ease
  const c = riskOn === false ? PALETTES.cool : PALETTES.mint
  return (
    <svg viewBox="0 -26 520 228" className={className} role="img" aria-label={describe(pending, confirm, riskOn)}>
      <defs>
        <linearGradient id="vial-rim" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#F7F3EB" />
          <stop offset="1" stopColor="#D8D1C3" />
        </linearGradient>
        <linearGradient id="vial-glass" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#050807" />
          <stop offset=".55" stopColor="#0D1513" />
          <stop offset="1" stopColor="#16231F" />
        </linearGradient>
        <radialGradient id={c.id} cx=".38" cy=".3" r=".8">
          <stop offset="0" stopColor={c.light} />
          <stop offset=".35" stopColor={c.mid} />
          <stop offset="1" stopColor={c.deep} />
        </radialGradient>
        <filter id="vial-blur" x="-50%" y="-50%" width="200%" height="200%">
          <feGaussianBlur stdDeviation="9" />
        </filter>
      </defs>
      {/* Final pose is a plain attribute (right even with motion off); the inner groups only animate it in. */}
      <g transform={`rotate(${angle.toFixed(2)} ${CX} ${CY})`}>
        <g className="tilt" style={{ ['--from-rot' as string]: `${(-angle).toFixed(2)}deg` }}>
          <rect x="4" y="4" width="512" height="168" rx="84" fill="url(#vial-rim)" />
          <rect x="26" y="26" width="468" height="124" rx="62" fill="url(#vial-glass)" />
          <rect x="26" y="26" width="468" height="124" rx="62" fill={c.mid} fillOpacity=".05" />
          {[-1, 1].map((s) => (
            <line key={s} x1={CX + s * 109} y1="51" x2={CX + s * 109} y2="125" stroke="#8E9A94" strokeWidth="10" strokeLinecap="round" />
          ))}
          <g transform={`translate(${offset.toFixed(1)} 0)`}>
            <g className="bubble" style={{ ['--from' as string]: `${(-offset).toFixed(1)}px` }}>
              <ellipse cx={CX} cy="84" rx="96" ry="57" fill={c.mid} opacity=".3" filter="url(#vial-blur)" />
              <ellipse cx={CX} cy="84" rx="77" ry="41" fill={`url(#${c.id})`} />
              <ellipse cx="235" cy="67" rx="28" ry="8" fill="#fff" fillOpacity=".7" />
            </g>
          </g>
          <line x1="88" y1="46" x2="432" y2="46" stroke="#fff" strokeOpacity=".1" strokeWidth="7" strokeLinecap="round" />
        </g>
      </g>
    </svg>
  )
}
