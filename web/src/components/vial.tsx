/**
 * The app icon's spirit level, live. Bubble dead center = steady. Each close against the
 * current side pushes it toward the end; at `confirm` closes the rule flips and it recentres.
 */
export function Vial({ pending, confirm, className = '' }: { pending: number; confirm: number; className?: string }) {
  const travel = 118
  const offset = confirm > 0 ? Math.min(pending / confirm, 1) * travel : 0
  return (
    <svg viewBox="0 0 520 176" className={className} role="img" aria-label={pending ? `${pending} of ${confirm} closes toward a switch` : 'Level'}>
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
        <radialGradient id="vial-bub" cx=".38" cy=".3" r=".8">
          <stop offset="0" stopColor="#E4FFF4" />
          <stop offset=".35" stopColor="#93F7CF" />
          <stop offset="1" stopColor="#36BE89" />
        </radialGradient>
        <filter id="vial-blur" x="-50%" y="-50%" width="200%" height="200%">
          <feGaussianBlur stdDeviation="9" />
        </filter>
      </defs>
      <rect x="4" y="4" width="512" height="168" rx="84" fill="url(#vial-rim)" />
      <rect x="26" y="26" width="468" height="124" rx="62" fill="url(#vial-glass)" />
      <rect x="26" y="26" width="468" height="124" rx="62" fill="#93F7CF" fillOpacity=".05" />
      {[-1, 1].map((s) => (
        <line key={s} x1={260 + s * 109} y1="51" x2={260 + s * 109} y2="125" stroke="#8E9A94" strokeWidth="10" strokeLinecap="round" />
      ))}
      {/* Final position is a plain attribute, so it is right even with motion off; the inner group only animates the drift in. */}
      <g transform={`translate(${offset.toFixed(1)} 0)`}>
        <g className="bubble" style={{ ['--from' as string]: `${(-offset).toFixed(1)}px` }}>
          <ellipse cx="260" cy="84" rx="96" ry="57" fill="#93F7CF" opacity=".3" filter="url(#vial-blur)" />
          <ellipse cx="260" cy="84" rx="77" ry="41" fill="url(#vial-bub)" />
          <ellipse cx="235" cy="67" rx="28" ry="8" fill="#fff" fillOpacity=".7" />
        </g>
      </g>
      <line x1="88" y1="46" x2="432" y2="46" stroke="#fff" strokeOpacity=".1" strokeWidth="7" strokeLinecap="round" />
    </svg>
  )
}
