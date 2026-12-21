# PetFinder.my - AI Fur Good: v4 Demo Video Storyboard (2:30, fail-closed template)

> **Status: TEMPLATE.** Record only after the real-image Kaggle GPU T4 x2 run. Every
> on-screen or spoken metric that depends on that run is `[PENDING_REAL_T4_RUN]`; read the
> value from `v4_candidate/v4_cv_report.md` and the gate JSON, never from memory. If the
> gate says `KEEP_V3_COVER`, use the alternate lines marked **(if rejected)**.

License: CC BY 4.0. Screen capture only: the local web app served from `web/` with
`python3 -m http.server 8080`, synthetic sample CSV, the owner's own pet photos or
public-domain photos. No live petfinder.my pages, no real adopter or rescuer data, no
faces of people.

Total runtime: 150 seconds. Voice-over is about 330 words at a calm pace.

| Time | Shot (screen) | Voice-over | On-screen text |
|---|---|---|---|
| 0:00-0:12 | Phone-style 390 px view, a listing with one dark photo and "URGENT FREE DOG" | "A shelter volunteer posts a dog late at night with one dark photo and four words. Listings like this wait longer." | "Before you publish: will this listing be slow to adopt?" |
| 0:12-0:30 | Section 1: risk score updates as fields change (vaccinated, description) | "Our page scores the listing in the browser as you type. No server, no upload, zero cost per listing." | Deployed v3_cover: GroupCV ROC-AUC 0.6895 |
| 0:30-0:50 | Section 6: drop 3 photos into the Best Cover Picker, best one highlighted | "Drop in a few photos of the same pet. Each one is scored as the cover and the page tells you which to put first." | "Photos never leave this device" |
| 0:50-1:05 | Toggle EN to BM; labels, tips and warnings switch | "Every label, tip and photo warning is in English and Bahasa Melayu." | "EN / BM" |
| 1:05-1:22 | Section 7: load the synthetic sample CSV, high-risk rows flagged, download checklist | "A shelter with fifty listings can triage all of them at once, in the tab, and download a checklist." | "Synthetic sample data" |
| 1:22-1:40 | Section 8: drag the calculator slider from 100 to 10,000 pets per month | "At ten thousand pets a month, inference in the browser still costs nothing. An always-on GPU or a per-call vision model does not." | "Illustrative prices, shown line by line" |
| 1:40-1:52 | Section 9: action card, then the browser print preview showing one A4 page | "Staff get a one-page action card for each pet: care steps, photo and description targets, the top three model tips." | "Print or save as PDF, nothing uploaded" |
| 1:52-2:12 | v4 gate report (`v4_cv_report.md`) and the Best Cover Picker status line | "We also distilled a 27 KB int8 photo CNN from a larger teacher. On real Kaggle photos it scored [PENDING_REAL_T4_RUN] GroupCV ROC-AUC against 0.6895, so the gate decided [PENDING_REAL_T4_RUN]." **(if rejected)** "It did not beat the deployed model, so the gate kept v3_cover, and the page says so." | Gate: [PENDING_REAL_T4_RUN] |
| 2:12-2:22 | Fairness audit markdown table, flagged rows highlighted | "We audit every subgroup: species, breed, age, state and rescuer size. Flagged groups: [PENDING_REAL_T4_RUN]. A score is an estimate, never a verdict on a pet." | "Groups under 50 listings are not scored" |
| 2:22-2:30 | Title card with repo and notebook names, licenses | "Free to run, private by design, honest about its limits." | "Code MIT, writeup CC BY 4.0, donations simulated" |

## Shot checklist before recording

- [ ] Real-run numbers copied from the report: student GroupCV AUC [PENDING_REAL_T4_RUN],
      same-fold v3_cover AUC [PENDING_REAL_T4_RUN], gate decision [PENDING_REAL_T4_RUN],
      flagged fairness groups [PENDING_REAL_T4_RUN].
- [ ] No `[PENDING_REAL_T4_RUN]` left in the voice-over or captions.
- [ ] Browser shows no extensions, bookmarks, account avatars, file paths or usernames.
- [ ] Synthetic banner state matches the bundle being shown.
- [ ] Captions burned in for both EN and BM segments.
