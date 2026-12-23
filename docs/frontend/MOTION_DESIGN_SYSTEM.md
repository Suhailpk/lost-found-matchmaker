# Matchmaker Motion Design System — Rediscover × The Archive

**Version:** Phase 5.13 (`2026-12-23`)
**Source of Truth:** [frontend/src/styles/tokens.css](../../frontend/src/styles/tokens.css) · [frontend/src/styles/base.css](../../frontend/src/styles/base.css) · [frontend/src/tokens/designTokens.ts](../../frontend/src/tokens/designTokens.ts)

---

## 1. Philosophy & Restraint

Matchmaker's motion system supports two visual voices without calling attention to itself:
- **Rediscover (Public & Owner Recovery):** Warm, calm transitions communicating reassurance, clarity, and relief (culminating in `"Together again."`).
- **The Archive (Staff Intake, Claims & Handovers):** Crisp, low-latency state changes prioritizing rapid triage without artificial waits or bouncing widgets.

**Strict Rules:**
- Zero external heavy runtime animation libraries (`0` added dependencies; pure CSS transitions & `@keyframes`).
- Animate only GPU-friendly compositor properties (`opacity`, `transform`) alongside subtle color/border transitions (`border-color`, `background-color`, `color`, `box-shadow`). Never transition `width`, `height`, `top`, `left`, or layout margins.
- Never delay form submission, AI search requests, navigation, or authorization checks to finish an animation.
- Every motion component includes an explicit `@media (prefers-reduced-motion: reduce)` rule layered alongside the global `base.css` and `tokens.css` guards.

---

## 2. Calibrated Duration & Easing Tokens

| Purpose | CSS Custom Property | Token Value (`normal`) | Reduced Motion | Primary Applied Surfaces |
| --- | --- | --- | --- | --- |
| Tactile button / chip press | `--duration-press` (`--duration-button-press`) | `100ms` | `0.01ms` | `.control:active`, `.ctaPrimaryLink:active`, `.filterChip:active` |
| Hover & focus border feedback | `--duration-hover` (`--duration-photo-hover`) | `150ms` | `0.01ms` | `.control:hover`, `.input`, `.select`, `.radioCard`, `.cardInteractive`, `.modeCard`, `.searchCard:focus-within`, nav links |
| Small state transitions | `--duration-state` | `190ms` | `0.01ms` | `.alert`, `.toastCard`, `.statePanel`, `LanguageSwitcher`, `.filterChip` selection |
| Modal dialog & drawer entry | `--duration-modal-drawer` | `240ms` | `0.01ms` | `.backdrop`, `.drawerBackdrop`, `.dialog`, `.drawerPanel`, `.drawerPanelBottom` |
| Content entrance | `--duration-entrance` (`--duration-page-reveal`, `--duration-photo-preview`) | `280ms` | `0.01ms` | `.reveal` (landing hero copy), `.figureReveal` (landing figure `45ms` offset), `.resultCardReveal` (search results) |
| Search card stagger step | `--duration-result-stagger` | `40ms` | `0.01ms` | Up to 3 eligible search result `ItemCard`s (`--result-index` `0..2`, max total offset `80ms`) |
| Recovery completion | `--duration-recovery-success` | `420ms` | `0.01ms` | `.recoverySignatureCard`, `.recoveryMedallion` (`"Together again."` / `"വീണ്ടും ഒത്തുചേർന്നു."`, only after backend `status === "completed"`) |

### Easing Curves

- `--ease-standard: cubic-bezier(0.2, 0, 0, 1)` — crisp archival snap for hover borders, tabs, controls, and dialogs.
- `--ease-calm: cubic-bezier(0.22, 1, 0.36, 1)` — gentle deceleration for landing content and up-to-three match cards.
- `--ease-recovery: cubic-bezier(0.16, 1, 0.3, 1)` — calm expressive settle for confirmed `"Together again."` recovery panels.

---

## 3. Reduced Motion Contract (`prefers-reduced-motion: reduce)`)

Two independent layers guarantee safe behavior for vestibular-sensitive users and OS reduced-motion preferences:
1. **Token Zeroing (`tokens.css`):** Collapses all `--duration-*` custom properties to `0.01ms`.
2. **Global + Component Disabling (`base.css` + CSS Modules):** Collapses `animation-duration` and `transition-duration` to `0.01ms !important` globally and sets `animation: none !important` / `transform: none` explicitly on decorative reveals (`.reveal`, `.figureReveal`, `.resultCardReveal`, `.pulseDiamond`, `.recoverySignatureCard`, `.recoveryMedallion`, `.alert`, `.statePanel`, `.cardInteractive:hover .itemMedia img`), keeping essential spinners static cleanly without hiding status text.
