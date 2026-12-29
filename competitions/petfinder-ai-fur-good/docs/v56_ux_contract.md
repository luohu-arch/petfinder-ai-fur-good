# PetFinder v5.6 K1-K2 UX contract (offline fast first load, 360 px touch, 3-step hand-off, lazy loading)

Pure academic track. 0 GPU, 0 network, 0 storage, 0 timers. This page builds on the frozen v5.5 page (web/v55/*,
unchanged) and follows the frozen Item 673 pre-flight blueprint. The gate is scripts/v56_verify.py (it reuses
the pinned scripts/v55_verify.py read-only); the unit tests are tests/test_v56_bundle.py.

## 1. Files and byte budgets

| File | Cap (B) | Load | Role |
|---|---|---|---|
| web/v56/index.html | 8,192 | first | shell; CSP line byte-identical to web/v55/index.html; noscript block |
| web/v56/app.css | 3,584 | first | v5.5 styles + 44px targets + 360 px single column |
| web/v56/core.js | 40,960 | first | poster studio, flag -> poster hand-off, EN/BM/ZH i18n, the lazy loader |
| web/v56/triage.js | 12,288 | lazy | synthetic triage list SIM-0001..SIM-0012 + TYPED-1, offline scoring |
| web/v56/model_v51.js | 249,117 exact | lazy | frozen model bundle wrapped as a script |
| web/v56/extras.js | 10,240 | lazy | manual stopwatch, donor sensitivity, repro card, showcase |
| web/v56/MANIFEST.json | 1,024 | never | sorted byte and SHA-256 list of the 6 web assets |

- First load (index.html + app.css + core.js) must stay <= 65,536 B; the full page (6 web assets) <= 327,680 B.
- model_v51.js = the 28 B prefix `"use strict";self.V56_MODEL=` + the frozen web/data/model_weights_v51.json
  (249,087 B, sha12 bf84f90a4bc8) + `;` and LF (2 B) = 249,117 B. A script wrapper is needed because the CSP
  sets connect-src 'none', so the JSON bundle cannot be fetched. The gate checks the inner slice hash.
- The frozen text-model vocabulary inside the bundle holds two English words that the reused scanners read as
  API names; the gate proves the wrapper is one strict-JSON data literal and pins those exact counts.

## 2. Lazy loading

- core.js holds the only script loader, `lazy(name, done)`, with the constant allowlist
  `["extras.js", "model_v51.js", "triage.js"]`. Any other name is refused before a script element is made.
  The allowlist is frozen (`Object.freeze(LAZY)`) and the gate pins every use of `LAZY` and `lazy`.
- Clicking "Open triage" (#nav-triage) loads triage.js, then model_v51.js. "Open optional tools" (#open-extras)
  loads extras.js. Each file loads at most once. Model status (#model-status) shows absent, loading, ready or
  failed; without the model the triage bands fall back to a synthetic age rule.

## 3. Flag -> poster hand-off (3 required actions, cap 4)

1. Click "Make poster" (button.to-poster with data-sim-id) on a triage card. core.js prefill() copies the pet
   name, the shelter ('Demo Shelter' unless typed) and the badge (urgent when the band is high, else adopt) and
   switches to the poster view. The banner (#prefill-banner) reads "Prefilled from SIM-0003 [simulated]".
2. Choose a photo (#photo); a placeholder is drawn when none is chosen.
3. Click "Download poster (PNG)" (#dl-poster).

- Transport is one in-memory function call. No address bar hash or query, no storage, no messaging between
  windows. The typed listing is TYPED-1 (#typed-name, #typed-go).
- State lives in memory only: locale, view, model, listings, selected, prefill, img, pending_blob_url.
- pending_blob_url: the previous download link is revoked when the next download starts, again inside the
  toBlob callback right before the new link is stored (rapid double clicks), and on pagehide.

## 4. 360 px and 44px rules (app.css)

- `button, select, input, [role=tab], .lang { min-height: 44px; min-width: 44px; }`
- `main` grid uses `repeat(auto-fit, minmax(min(100%, 300px), 1fr))`; a `max-width: 400px` media rule switches
  to one column with 12 px padding.
- `img, canvas, input, select, table { max-width: 100%; box-sizing: border-box; }`; long cells use
  `overflow-wrap: anywhere`.
- No fixed width or min-width above 336 px; no overflow-x: hidden (or overflow: hidden) anywhere, so the
  360 px no-horizontal-scroll invariant is not masked. The real-phone 360 px scroll check is NOT_YET_RUN.
- app.css holds no CSS comment. No later rule may lower min-width or min-height below 44px (the only exception
  is `.panel { min-width: 0; }`), and zoom, transform, scale, all, custom properties and var() are not used.

## 5. Zero-timer and zero-network invariants

- web/v56/* uses no timer at all: no setTimeout, setInterval, requestIdleCallback, setImmediate or
  requestAnimationFrame (v5.5 used one setTimeout to revoke a download link; v5.6 revokes on the next download
  and on pagehide instead). The stopwatch reads performance.now() only on the Start and Stop clicks.
- No fetch, XMLHttpRequest, WebSocket, EventSource, sendBeacon, RTCPeerConnection or Worker; no local or session
  storage, indexedDB, caches or cookies; no innerHTML, outerHTML, insertAdjacentHTML, document.write, eval or
  Function; no external URL. All text is set with textContent.

## 6. Honest labels

- BM and ZH copy keeps the literal NEEDS_NATIVE_REVIEW marker in review_status; no string claims a native
  review and no reviewer is named. A missing key shows the English text plus a visible [untranslated] marker.
  document.documentElement.lang switches between en, ms and zh-Hans. ZH poster text wraps per character.
- Field metric M11 (native-speaker copy acceptance) stays UNMEASURED_PENDING_PILOT.
- Money figures, the donor sensitivity table, triage bands and the showcase carry [simulated]. The listings are
  synthetic; no real listing or training ID appears. Lab checks (360 px scroll, poster render time on a real
  phone) are NOT_YET_RUN.
