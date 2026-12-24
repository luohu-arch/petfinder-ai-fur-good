# PetFinder.my - AI Fur Good: v4 Demo Video Storyboard (2:30)

> **Status: READY TO RECORD.** Every on-screen or spoken metric is copied verbatim from
> the real-image Kaggle GPU T4 x2 run: `docs/v4_cv_report.md`,
> `docs/v4_promotion_gate.json` (decision `PROMOTE_V4_STUDENT`, 10 of 10 checks passed)
> and `docs/fairness_audit_v4.md`. Read numbers from those files, never from memory.

License: CC BY 4.0. Screen capture only: the local web app served from `web/` with
`python3 -m http.server 8080`, synthetic sample CSV, the owner's own pet photos or
public-domain photos. No live petfinder.my pages, no real adopter or rescuer data, no
faces of people.

Total runtime: 150 seconds. The rendered v4.1 cut is silent and captioned (see "v4.1 rendered
cut" below); the Narration column is the caption script, not a recorded voice-over.

| Time | Shot (screen) | Narration (caption script) | On-screen text |
|---|---|---|---|
| 0:00-0:12 | Phone-style 390 px view, a listing with one dark photo and "URGENT FREE DOG" | "A shelter volunteer posts a dog late at night with one dark photo and four words. Listings like this wait longer." | "Before you publish: will this listing be slow to adopt?" |
| 0:12-0:30 | Section 1: risk score updates as fields change (vaccinated, description) | "Our page scores the listing in the browser as you type. No server, no upload, zero cost per listing." | Deployed v4_student: GroupCV ROC-AUC 0.6907 |
| 0:30-0:50 | Section 6: drop 3 photos into the Best Cover Picker, best one highlighted | "Drop in a few photos of the same pet. Each one is scored as the cover and the page tells you which to put first." | "Photos never leave this device" |
| 0:50-1:05 | Toggle EN to BM; labels, tips and warnings switch | "Every label, tip and photo warning is in English and Bahasa Melayu." | "EN / BM" |
| 1:05-1:22 | Section 7: load the synthetic sample CSV, high-risk rows flagged, download checklist | "A shelter with fifty listings can triage all of them at once, in the tab, and download a checklist." | "Synthetic sample data" |
| 1:22-1:40 | Section 8: drag the calculator slider from 100 to 10,000 pets per month | "At ten thousand pets a month, inference in the browser still costs nothing. An always-on GPU or a per-call vision model does not." | "Illustrative prices, shown line by line" |
| 1:40-1:52 | Section 9: action card, then the browser Save as PDF preview showing one A4 page | "Staff get a one-page PDF checklist for each pet: care steps, photo and description targets, the top three model tips." | "Save as PDF, nothing uploaded" |
| 1:52-2:12 | v4 gate report (`v4_cv_report.md`) and the Best Cover Picker status line | "We distilled a 27 KB int8 photo CNN from a larger teacher. On 14,652 real Kaggle covers it scored 0.6907 GroupCV ROC-AUC against 0.6895 on the same folds, a small gain, so the gate promoted it and it now runs in the page." | Gate: PROMOTE_V4_STUDENT, 10/10 checks |
| 2:12-2:22 | Fairness audit markdown table, flagged rows highlighted | "Species, breed group, age and rescuer size look even. The flags are in smaller groups: Persian, Siamese and Domestic Long Hair cats, and five states, and five more states are too small to score. A score is an estimate, never a verdict on a pet." | "10-bin ECE 0.0146; groups under 50 listings are not scored" |
| 2:22-2:30 | Title card with repo and notebook names, licenses | "Free to run, private by design, honest about its limits." | "Code MIT, writeup CC BY 4.0, donations simulated" |

## Shot checklist before recording

- [x] Real-run numbers copied from the report: student GroupCV AUC 0.6907,
      same-fold v3_cover AUC 0.6895, gate decision PROMOTE_V4_STUDENT, flagged fairness
      groups breed1 (Domestic Long Hair, Siamese, Persian) and state (Perak,
      Negeri Sembilan, Melaka, Kedah, Pahang); Terengganu, Sabah, Kelantan, Sarawak and
      Labuan suppressed (n < 50).
- [x] Calibration caption uses the audit's 10-bin ECE 0.0146; the report's 0.0063 is the
      same predictions in 5 bins, so never show 0.0063 without saying "5 bins".
- [x] No placeholder left in the voice-over or captions.
- [x] Best Cover Picker status line reads "Micro-CNN student active" before recording
      (`scripts/build_v41_demo_video.py` aborts otherwise).
- [x] Browser shows no extensions, bookmarks, account avatars, file paths or usernames
      (headless Chrome page captures only, no browser UI).
- [x] Synthetic banner state matches the bundle being shown (the builder aborts if the
      banner is visible with the real bundle).
- [x] Captions burned in for both EN and BM segments.

## v4.1 rendered cut

`scripts/build_v41_demo_video.py` renders this storyboard as a silent, captioned
1280x720 H.264 video (18 shots, exactly 2:30, always under 3:00) from the live page in
headless Chrome. It follows the shots above in the same order, adds an opening metrics card
(10-bin ECE 0.0146), splits the photo shot into "upload" and "Make cover" (score box,
photo status line and action-card risk shown before and after), moves the calculator
straight to 10,000 pets, adds money-flow, anti-abuse and 1,000-MAU dashboard shots after it,
shows the A4 print layout after the action card and adds a Kaggle Notebook reproduce card
after the gate. On-screen numbers are read back from the page or parsed from the T4
artifacts at build time; the voice-over lines above become burned-in captions. Test
photos are drawn procedurally by the builder (no real pet photos, no people).
`python3 scripts/build_v41_demo_video.py --plan` prints the exact timeline.
