# PetFinder.my - AI Fur Good: v4.1 Release Checklist

License: CC BY 4.0. Every external step below (push, Pages deploy, YouTube upload, Kaggle
submission) is done by the human owner by hand. Agents only build and verify locally
(`AGENTS.md` rules 1 and 6): no automated login, upload, push or submission.

The release ships three things:

1. the static page (`web/`) on GitHub Pages for `luohu-arch/petfinder-ai-fur-good`,
2. the judge demo video (`petfinder_v41_judge_demo.mp4`, <= 3:00) as a YouTube Unlisted video,
3. the Kaggle Writeup (`docs/v4_writeup_draft.md`, <= 1,500 words) with the video attached.

## 0. Local gate (must print `PASS`)

Run from `competitions/petfinder-ai-fur-good/`:

```sh
python3 -m unittest discover -s tests                 # 0 failures
python3 scripts/build_v4_notebook.py --check           # rc 0, "undefined_names": 0
python3 scripts/build_v41_demo_video.py --plan         # timeline <= 180 s, "caption_problems": []
python3 scripts/build_v41_demo_video.py --out-dir <release-dir>
python3 scripts/verify_v41_release.py --video <release-dir>/petfinder_v41_judge_demo.mp4
(cd <release-dir> && shasum -a 256 -c SHA256SUMS)
```

`verify_v41_release.py` fails closed unless all of these hold:

- [ ] `web/data/model_weights.json` SHA-256 is
      `3776db3b243031c0a13760643f04d962824168796914a2af5abed78470df556b` (the promoted
      `v4_student` bundle, 157,912 bytes) and `web/data/fallback_bundle.js` mirrors it.
- [ ] Writeup <= 1,500 words; every metric matches `docs/v4_promotion_gate.json`,
      `docs/v4_cv_report.md`, `docs/fairness_audit_v4.json` and the bundle metadata.
- [ ] 0 placeholders, 0 emails, 0 home paths, 0 local usernames, 0 private ID hashes.
- [ ] Every link is https on the release allowlist; every cited repo path exists.
- [ ] `node --check` passes on all 11 JavaScript files; the notebook audit is clean.
- [ ] The MP4 is H.264, yuv420p, 1280x720, 30 fps, <= 180 s, faststart, AAC stereo, and
      `SHA256SUMS` matches.

The MP4, keyframe sheet and `SHA256SUMS` stay outside git (`**/assets/*.mp4` is ignored;
never commit large binaries).

## 1. Watch the video once, end to end

- [ ] Open `petfinder_v41_keyframes.png` first: one frame per shot, with timestamps.
- [ ] Every number on screen is either read live from the page or parsed from the T4
      artifacts. Spot-check: GroupCV ROC-AUC 0.6907 vs 0.6895, Macro-F1 0.6449, Brier
      0.2227, ECE 0.0063 always labelled "5 bins", 10-bin ECE 0.0146, 27,072-byte student
      in a 157,912-byte bundle, gate `PROMOTE_V4_STUDENT` 10/10.
- [ ] No browser chrome, bookmarks, avatars, notifications, file paths or usernames.
- [ ] The synthetic banner is hidden (real bundle loaded) and the Best Cover Picker status
      reads "Micro-CNN student active".
- [ ] Test photos are the procedurally drawn ones (no real pet owner's photo, no faces).
- [ ] Audio is a silent stereo AAC track (no voice-over, no music licence to clear).

## 2. GitHub Pages (`luohu-arch/petfinder-ai-fur-good`)

- [ ] Review the branch diff locally; the owner merges and pushes by hand.
- [ ] The `Deploy PetFinder.my Static Demo to GitHub Pages` workflow publishes
      `competitions/petfinder-ai-fur-good/web` on push to `main`; wait for it to finish
      green in the Actions tab.
- [ ] Open https://luohu-arch.github.io/petfinder-ai-fur-good/ in a private window:
      synthetic banner hidden, score shows `85.1%` for the default "URGENT FREE DOG"
      listing, Best Cover Picker says "Micro-CNN student active", EN / BM toggles, CSV
      sample loads, calculator reaches 10,000 pets at $0.00 for edge inference, and
      "Save as PDF" previews one A4 page.
- [ ] DevTools console shows 0 errors; the Network tab shows only same-origin requests.

## 3. YouTube (Unlisted)

- [ ] Upload `petfinder_v41_judge_demo.mp4` from the release folder by hand.
- [ ] Visibility **Unlisted**; "No, it's not made for kids"; comments may stay off.
- [ ] Title: `PetFinder.my - AI Fur Good v4.1: in-browser shelter listing coach (demo)`.
- [ ] Description: one line on what the page does, the Pages link, the repo link, and
      "Test photos are procedurally drawn; donations and sponsor matches are simulated.
      Code MIT, writeup CC BY 4.0." No personal contact details.
- [ ] After processing, play it once in a private window and confirm the duration
      matches the local file (under 3:00) and the captions are readable at 720p.

## 4. Kaggle Writeup

- [ ] Paste `docs/v4_writeup_draft.md` from the line after the title; the Kaggle title
      field gets the title line. Tables and code spans render in Kaggle markdown.
- [ ] Attach the YouTube Unlisted link in the Writeup's media / video field.
- [ ] Link the public Kaggle notebook and the repo / Pages links from the Writeup header.
- [ ] Choose the track(s) and confirm the licence fields: writeup CC BY 4.0, code MIT.
- [ ] Re-read section 6 (honesty and limits) and section 4 (flagged cohorts) on the
      Kaggle preview; nothing there may be shortened away.
- [ ] Submit by hand before the deadline; keep a local copy of the submitted text.

## 5. After release

- [ ] Re-run `python3 scripts/verify_v41_release.py --video <release-dir>/petfinder_v41_judge_demo.mp4`
      on `main` after the merge; it must still print `PASS`.
- [ ] Record the published YouTube link and the Writeup link in the top-level `README.md`
      in a follow-up commit (the owner pushes).
