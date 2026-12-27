# v5.4 judge-killer UX bundle (/v54/)

Static, offline, client-side-only demo served by GitHub Pages at `/v54/` (the Pages artifact is the
`competitions/petfinder-ai-fur-good/web` folder, so `web/v54/` maps to `/v54/`, next to the live `/v52/`).
This addition is strictly additive: no file that existed before it was changed, including `/v52/`, the v5.1
weights, the frozen cost summary, the v5.2.1 Writeup draft, the launch card and the launch preflight.

## What judges see

1. **One-click poster generator** in English, Bahasa Malaysia and Simplified Chinese, sized for WhatsApp
   status (1080x1920), WhatsApp chat card (1080x1080) and Instagram portrait (1080x1350). Adoption and
   fundraising variants; fundraising posters carry a baked-in `[simulated]` watermark. Native share sheet
   with files where supported, download fallback elsewhere, caption copy. Synthetic demo pet only; images
   stay digital (no print or document export).
2. **Photo enhancement A/B comparison** on a local Canvas (gray-world white balance plus levels stretch)
   with a keyboard slider. Labelled "Photo guidance only. The adoption model does not use pixels." Photos
   never leave the device.
3. **Anti-abuse checklist C1-C7**: no money through the app, `[simulated]` watermark, no payment payload in
   share text, similar-text duplicate flag, local render rate limit, email and phone redaction in captions,
   every number labelled `[simulated]`.
4. **Shelter ROI panel** (all rows `[simulated]`), reconciled to `static_cached_classical` in the frozen
   `web/data/cost_summary.json`: 25 donors x $12.00 = $300.00 gross, $16.20 fees, hosting $1.50 conservative
   vs $0.0847 paid CDN vs $0.00 GitHub Pages, $282.30 net (94.1%), break-even 1 donor; 15% sponsor match
   $45.00, $325.69 net (94.4%). No payment, card or form fields exist.
5. **Judge tour / award map** with only the real awards: Main 1st, 2nd and 3rd, Budget Deployment,
   Community Engagement and Premium Feature.

## Provenance

The four files in `web/v54/` (`index.html`, `app.css`, `app.js`, `MANIFEST.json`) are the byte-exact output
of the sealed, separately blind-reviewed `petfinder-v54-judge-killer-ux-kit` v1.1.0 (SHA256SUMS
`d97f7f9009092865ab00af5e15c165b56fe77f2df0da80f69c47318252417b69`), built from the frozen cost summary
(`d7289c5fb717443c0f99e3498ada765246574966a0db43c10c9f1bfee8e5b229`) with the default synthetic demo pet:

| File | Bytes | SHA-256 |
|---|---:|---|
| `index.html` | 8,573 | `de9467e2ae0b1a5ccbf9d358242e2e2258c9dc8b2fa2ab3b7637a2614bb30ff1` |
| `app.css` | 1,346 | `b14f8833b464b42489e9b863348081e3afb091733d90e131f32629037f51ca51` |
| `app.js` | 24,543 | `15c355e9e8b5d3593bf74d1d131d31ffcef7a7d9f67502c79f2de4cef9741a1f` |
| `MANIFEST.json` | 600 | `aabee314896ac9d8f76917e215032aa5222dd268ae7496a549b59f493890831a` |

The kit refuses to write into any repository path, so it was run into a private temp directory and the
output copied unchanged.

## Verification

Run from `competitions/petfinder-ai-fur-good/`:

```
python3 -I -B scripts/v54_ux_verify.py check [--train-csv data/raw/train.csv] [--kit KIT_DIR]
V54_TRAIN_CSV=data/raw/train.csv V54_KIT_DIR=KIT_DIR python3 -I -B -W error tests/test_v54_ux_bundle.py
node --check web/v54/app.js
```

The test file is run by path: isolated mode (`-I`) leaves the current directory off `sys.path`, so
`-m unittest` with a dotted module name cannot import it. With both variables set every test runs (0 skips); without
them the training-ID scan, the regeneration test and the kit-dir tamper replays are skipped.

`scripts/v54_ux_verify.py` (stdlib only, read only) checks the exact file set, pinned bytes and hashes,
ASCII/LF hygiene, MANIFEST hashes and cost pin, the exact Content-Security-Policy (`default-src 'none'`,
self scripts/styles/images only), zero external URLs, protocol-relative, IPv4 or bare public hosts, CDN,
font, tracker and network-API tokens, the ROI figures and the app.js ECON literal reconciled field by field
to `static_cached_classical` in the frozen cost summary, controls C1-C7, the three locales and the real
award list, zero emails, home paths or other identities, zero of the 20,588 training PetID/RescuerID values
(with `--train-csv`), unchanged frozen surfaces (with live `/v52/` file set), and, with `--kit`,
byte-identical regeneration by the sealed kit. Exit 0 = `V54_UX_BUNDLE_GO`, 1 = `V54_UX_BUNDLE_NO_GO`,
2 = refused.

Hardening (Delta-1, Item 576 R0 `I-1..I-5`, `N-1..N-4`):

- `index.html` is read by a single-pass, linear-time tokenizer instead of regular expressions: allow-listed
  tags only, exactly one CSP meta tag inside `<head>` before the script, no other `http-equiv` (so no
  refresh), exactly one empty `<script src="app.js" defer>`, no `on*` attribute, `style` attribute or
  `<style>` however it is delimited, no comments, no `javascript:`/`data:`/`vbscript:` values and no
  URL-bearing attribute except the two local assets. Stray `<`, unterminated tags, quotes or raw-text
  elements, and more than 1,024 tags or attributes fail closed.
- Every regular expression is linear time (anchored or bounded); 72 KiB adversarial probes finish under
  25 ms on Python 3.9, 3.12 and 3.13, and the tests assert that budget.
- URL, banned-token, privacy and training-ID scans run on the raw text and on a decoded view (HTML
  entities, JS/JSON `\uXXXX`, `\u{...}` and `\xXX` escapes, CSS escapes), case-insensitively; `//` is
  counted in every file, including `app.js`. Oversized numeric references and more than 1,024 `&` in
  HTML or 2,048 `\` in JS/CSS in one file fail closed.
- Empty or whitespace-only `--train-csv`/`--kit` values, and empty or header-only training CSVs, are
  refused (exit 2), never a silent GO.
- Every path is checked with `lstat` on each component (no symlink anywhere, including `web/`, `web/v52/`
  and `web/data/`) and files are opened with `O_NOFOLLOW|O_NONBLOCK` and must be regular (no FIFO). The
  kit directory must hold exactly the files listed in its pinned `SHA256SUMS`, none a symlink; the verified
  bytes are copied into a private temp dir and the kit is run from that copy.
- Paths given on the command line must therefore be real paths; a path through a symlinked directory
  (for example macOS `/tmp` or `/var`) is refused.

`tests/test_v54_ux_bundle.py` runs those checks plus negative cases on in-memory copies and realpath'd
private temp copies, with `socket.socket`, `socket.create_connection` and `socket.getaddrinfo` blocked; it
replays every R0 proof of concept (the 13 offline bypasses, empty flags and CSVs, ancestor, leaf, FIFO and
kit-dir symlink tampering, case and escape evasion) and asserts the 72 KiB timing budget.

## Limits

- Everything monetary is simulated; the app never handles money, cards or donor data.
- The photo tool is guidance only and is not an input to the adoption model.
- The bundle uses a synthetic demo pet; no real listing, photo or training record is embedded.
- Publishing `/v54/` happens only when the owner pushes to `main`; this change is a local commit.
