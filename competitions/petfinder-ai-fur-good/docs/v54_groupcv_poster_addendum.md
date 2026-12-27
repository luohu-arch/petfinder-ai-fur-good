# v5.4 addendum: honest GroupCV ablation and an offline trilingual poster and photo studio

Status: research and demo addendum (draft for the Writeup and demo video). Nothing here changes the shipped
model bundle, the live /v52/ app or the sealed /v54/ UX bundle. CPU only, 0 GPU hours, no network.

## 1. GroupCV ablation (scripts/v54_groupcv_ablation.py)

Metric, exactly as the repo defines it: ROC-AUC of P(AdoptionSpeed >= 3), pooled out-of-fold over the same
5 outer RescuerID-disjoint folds the v5 heads were published on (src/v2_train.outer_splits "group", i.e.
the deterministic stratified group k-fold in src/model_pipeline.py, seed 42). Every outer fold and every
inner fold shares 0 rescuers (proof per fold in docs/v54_groupcv_ablation_report.json). The baseline heads
were refit with the repo's own v5 code on the same folds and reproduce the published v5.2.2 figures exactly
(teacher 0.7072, on-device batch student 0.7038). The task brief quoted 0.7065 / 0.7021; those figures do not
appear anywhere in the repo, so the repo-defined 0.7072 / 0.7038 are used.

Gate, fixed before the run: a student candidate needs pooled AUC >= +0.0010 over the baseline student and a
win on >= 4 of 5 folds; a calibration candidate must improve pooled log loss and ECE and win log loss on >= 4
of 5 folds.

| Head | Pooled AUC | Delta vs student | Folds won | Log loss | ECE |
|---|---:|---:|---:|---:|---:|
| v5.2.2 teacher (baseline, reference) | 0.7072 | n/a | n/a | 0.6249 | 0.0097 |
| v5.2.2 batch student (baseline, shipped) | 0.7038 | 0 | n/a | 0.6276 | 0.0124 |
| teacher + 12 label-free x54 features (reference) | 0.7073 | n/a | n/a | 0.6248 | 0.0067 |
| student + x54, distilled from x54 teacher | 0.7023 | -0.0015 | 0/5 | 0.6288 | 0.0138 |
| student + x54, distilled from baseline teacher | 0.7031 | -0.0007 | 1/5 | 0.6282 | 0.0119 |
| baseline student, Platt forced on inner OOF | 0.7038 | 0 | 0/5 | 0.6276 | 0.0124 |
| baseline student, isotonic on inner OOF | 0.7033 | -0.0005 | 1/5 (log loss) | 0.6302 | 0.0165 |

Verdict: KEEP_BASELINE_V522. No candidate beats the shipped student. The x54 interactions add +0.0001 to the
server-side teacher only (within noise) and lose AUC once distilled into the on-device student. Forced Platt
equals the shipped calibration (the shipped student already keeps its inner-OOF Platt), and isotonic
calibration overfits the inner folds (worse log loss and ECE). Nothing was exported or retuned on the outer
folds. AUC values are rounded to 4 decimals by the repo metric helper. Run time: about 272 s wall on CPU
with 5 processes.

Reproduce (needs the repo venv with numpy and scikit-learn and the competition train.csv; read only):

    <venv python> -B scripts/v54_groupcv_ablation.py run --data <train.csv> --out-json <new.json> --workers 5
    python3 -I -B scripts/v54_groupcv_ablation.py check-report --report docs/v54_groupcv_ablation_report.json

## 2. Offline trilingual poster and photo studio (web/v54_poster/)

A shelter volunteer picks a pet photo, crops, rotates and adjusts brightness and contrast, and gets a
ready-to-share poster in English, Bahasa Melayu or Chinese:

- four canvas presets: WhatsApp 1080 x 1350 and 1080 x 1080, Instagram 1080 x 1350 and 1080 x 1920 story;
- three deterministic badge templates: ready for adoption, urgent (waiting over a month, the same
  AdoptionSpeed >= 3 notion the model scores) and shelter fundraising with a progress bar (marked simulated:
  no money moves through the page);
- downloads: the poster PNG and the edited photo PNG, both created in the browser from canvas blobs.

Privacy and safety story for judges: the photo never leaves the device. The page has a strict CSP
(default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'none';
...), no CDN, no web fonts, no external URL, no network or storage API, no dynamic code and no raw HTML
insertion; all text goes through textContent or canvas fillText. All source files are pure ASCII; Chinese
strings are JS unicode escapes. MANIFEST.json pins every file by size and SHA-256.

Verify offline (stdlib only):

    python3 -I -B scripts/v54_poster_verify.py check --train-csv <train.csv>
    python3 -I -B -W error tests/test_v54_poster_bundle.py

## 3. Demo video beat (about 20 s)

Open web/v54_poster/index.html with networking off, switch EN to BM to ZH, load a synthetic demo photo,
rotate and brighten it, switch WhatsApp to Instagram story, pick the urgent badge, download the PNG.
Closing line: "Same honest CV, now one tap from a shelter phone to a shareable poster, fully offline."

Known limits: the poster renders with the device's own fonts (CJK glyphs need a system CJK font); SVG export
was left out because a standalone SVG needs an external namespace URL, so the bundle exports PNG only.
