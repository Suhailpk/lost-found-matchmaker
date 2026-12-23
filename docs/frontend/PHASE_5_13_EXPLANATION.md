# Phase 5.13 Learning Guide — CSS Transitions, Keyframes, Reduced Motion & Layout Stability

This guide explains how Phase 5.13 refines **Lost & Found Matchmaker** visually using lightweight CSS motion primitives without slowing the React app or compromising accessibility.

---

## 1. CSS Transitions vs. Keyframes: When to Use Which

- **CSS `transition` (Micro-interactions & State Changes):** Best when an element shifts smoothly between two states driven by user interaction—such as hovering over a button (`border-color`, `background-color` over `150ms`), pressing down (`transform: translateY(1px)` over `100ms`), focusing an input field, or toggling `LanguageSwitcher`. If a user clicks repeatedly or interrupts a transition midway, browsers interpolate seamlessly from the current frame.
- **CSS `@keyframes` (Mounted Entrances & Continuous Indicators):** Best when a component enters the DOM for the first time—such as a modal `Dialog` fading its scrim and rising slightly (`240ms`), an `Alert` panel appearing, a confirmed `"Together again."` recovery banner settling gently (`420ms`), or `SearchLoadingPanel`'s terracotta recognition diamond pulsing continuously while a genuine OpenCLIP request is in flight.

---

## 2. Compositor-Friendly Properties (`transform` and `opacity`) vs. Layout Shifts (`CLS`)

Every browser renders pixels through three main steps: **Layout** (geometry widths/positions) -> **Paint** (drawing pixels) -> **Composite** (moving/blending GPU layers).

- Animating **`width`**, **`height`**, **`top`**, **`left`**, or **`margin`** forces the browser to recompute Layout across neighboring elements on *every* frame (~60 times/second), causing visual stutter and **Cumulative Layout Shift (`CLS`)**—elements jumping underneath a user's pointer!
- Animating **`opacity`** and **`transform`** (`translateY`, `scale`, `rotate`) runs directly on the compositor stage without touching page geometry, keeping animation-caused **`CLS = 0.00`**.
- Reserving fixed aspect ratios on image frames (`aspect-ratio: 4 / 3` on `.frameWrap` in `Images.module.css`) ensures that even lazily loaded photographs (`loading="lazy" decoding="async"`) never push cards downward when their bytes arrive.

---

## 3. Why Undefined CSS Variables Silently Break Visual Details

During Phase 5.13's CSS audit, static inspection caught 13 `var(--...)` references pointing to non-existent token names (including `--color-tertiary-accent` on `SearchLoadingPanel`'s `.pulseDiamond` and `--color-info` / `--color-info-container` on `OwnerReportDetailPage` timeline step markers). In CSS, an undefined `var(--missing)` without a fallback evaluates to `initial`/`transparent`, silently hiding indicators even when TypeScript and `vite build` succeed cleanly! Automated tests in `motion-and-refinement.test.tsx` now scan every CSS module against `tokens.css` so no undefined variable can regress quietly.

---

## 4. `prefers-reduced-motion: reduce` Without Losing Feedback

Some users experience motion sickness, dizziness, or distraction from zooming, sliding, or pulsing UI elements. Respecting `@media (prefers-reduced-motion: reduce)` does **not** mean removing status feedback:

- Entrance animations (`.reveal`, `.figureReveal`, `.resultCardReveal`, `.recoverySignatureCard`) switch cleanly to `animation: none`, displaying final high-contrast text and sage badges immediately (`0ms`).
- Hover/focus border highlights remain clear, while photo zoom (`scale(1.02)`) and pulsing diamonds stop moving cleanly—still clearly paired with semantic status text, headings, and screen-reader announcements (`role="status"` / `role="alert"`).
