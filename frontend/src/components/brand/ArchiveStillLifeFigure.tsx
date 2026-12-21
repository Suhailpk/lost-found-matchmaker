/**
 * Original archival still-life vector illustration reflecting the Stitch
 * "Rediscover x The Archive" studio still-life composition (leather wallet,
 * woven-strap field wristwatch, eyeglasses, insulated bottle on warm linen).
 *
 * Used as a rights-safe editorial visual until upstream Stitch photography
 * licenses/provenance are cleared for production distribution.
 */
export function ArchiveStillLifeFigure() {
  return (
    <svg
      viewBox="0 0 800 600"
      width="800"
      height="600"
      role="img"
      aria-label="Original editorial archival still-life illustration showing a warm brown wallet, woven-strap field wristwatch, eyeglasses, and insulated water bottle arranged on warm linen."
      style={{
        width: "100%",
        height: "auto",
        display: "block",
        borderRadius: "var(--radius-sm)",
      }}
    >
      <defs>
        <linearGradient id="linenSurface" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#FAF8F3" />
          <stop offset="100%" stopColor="#EAE6DA" />
        </linearGradient>
        <linearGradient id="windowGlow" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#DCE4D7" stopOpacity="0.65" />
          <stop offset="100%" stopColor="#F5F2E9" stopOpacity="0.25" />
        </linearGradient>
      </defs>

      {/* Soft archival daylight backdrop */}
      <rect width="800" height="600" fill="url(#windowGlow)" />
      <path d="M0 190 L520 55 L800 120 L800 600 L0 600 Z" fill="url(#linenSurface)" />
      <path
        d="M0 190 L520 55 L800 120"
        fill="none"
        stroke="#D3D5CB"
        strokeWidth="2"
      />

      {/* Ceramic pot + botanical accent on windowsill */}
      <g transform="translate(95 68)">
        <ellipse cx="75" cy="128" rx="48" ry="12" fill="#D3D5CB" opacity="0.55" />
        <path d="M40 72 L110 72 L100 124 Q75 132 50 124 Z" fill="#EAE6DA" stroke="#737873" strokeWidth="2" />
        <ellipse cx="75" cy="60" rx="38" ry="18" fill="#426559" opacity="0.88" />
        <ellipse cx="75" cy="54" rx="22" ry="12" fill="#1D4035" opacity="0.92" />
        <circle cx="75" cy="50" r="7" fill="#DCE4D7" />
      </g>

      {/* Object 1: Terracotta Leather Bifold Wallet */}
      <g transform="translate(135 305) rotate(-14)">
        <rect x="6" y="14" width="152" height="128" rx="14" fill="#242925" opacity="0.1" />
        <rect x="0" y="0" width="152" height="128" rx="14" fill="#94492C" stroke="#591D03" strokeWidth="2.5" />
        <rect x="10" y="10" width="132" height="108" rx="9" fill="none" stroke="#BA6747" strokeWidth="1.5" strokeDasharray="6 5" />
        <path d="M126 0 L152 0 L152 128 L126 128 Z" fill="#BA6747" opacity="0.28" />
      </g>

      {/* Object 2: Woven Olive Strap Field Wristwatch */}
      <g transform="translate(335 255) rotate(-14)">
        <rect x="16" y="0" width="48" height="225" rx="10" fill="#426559" stroke="#1D4035" strokeWidth="2.5" />
        <rect x="14" y="18" width="52" height="10" rx="3" fill="#BA6747" />
        <circle cx="40" cy="112" r="36" fill="#FAF8F3" stroke="#94492C" strokeWidth="5" />
        <circle cx="40" cy="112" r="28" fill="#FFFFFF" stroke="#D3D5CB" strokeWidth="1.5" />
        <path d="M40 112 L40 94 M40 112 L54 118" stroke="#1D4035" strokeWidth="2.5" strokeLinecap="round" />
        <circle cx="40" cy="112" r="3" fill="#BA6747" />
      </g>

      {/* Object 3: Eyeglasses */}
      <g transform="translate(432 272) rotate(18)">
        <ellipse cx="42" cy="48" rx="34" ry="30" fill="#FFFFFF" fillOpacity="0.45" stroke="#434843" strokeWidth="6" />
        <ellipse cx="122" cy="48" rx="34" ry="30" fill="#FFFFFF" fillOpacity="0.45" stroke="#434843" strokeWidth="6" />
        <path d="M76 46 Q82 38 88 46" fill="none" stroke="#434843" strokeWidth="5" strokeLinecap="round" />
        <path d="M12 36 L68 -18 M152 36 L112 -22" fill="none" stroke="#591D03" strokeWidth="4.5" strokeLinecap="round" />
      </g>

      {/* Object 4: Matte Olive Insulated Water Bottle */}
      <g transform="translate(555 110) rotate(8)">
        <ellipse cx="76" cy="285" rx="60" ry="18" fill="#242925" opacity="0.12" />
        <rect x="22" y="70" width="108" height="205" rx="32" fill="#1D4035" stroke="#13362C" strokeWidth="2.5" />
        <rect x="44" y="48" width="64" height="24" rx="4" fill="#D3D5CB" />
        <rect x="38" y="12" width="76" height="40" rx="12" fill="#242925" />
        <path d="M114 24 C138 22 142 52 114 54" fill="none" stroke="#242925" strokeWidth="6" strokeLinecap="round" />
        <rect x="42" y="96" width="14" height="145" rx="7" fill="#DCE4D7" opacity="0.18" />
      </g>

      {/* Subtle recognition corner brackets at frame perimeter */}
      <path d="M24 54 V28 H50 M750 28 H776 V54 M24 546 V572 H50 M750 572 H776 V546" fill="none" stroke="#1D4035" strokeWidth="2.5" strokeLinecap="round" opacity="0.45" />
    </svg>
  );
}
