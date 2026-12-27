# AI Fur Good v5.2.1 demo video script (172.5 s, under 3:00)

Academic entry `luohu-arch`. Default-off v5.2.1 candidate material: nothing under `web/` changes, and this page is
not linked from the live app or the launched v5.2 Writeup. 0 GPU, 0 network, $0. No video file is committed to git;
the owner records the screen clips and assembles the cut offline with the recipe below.

**Every example in this video is synthetic.** The listing on screen is the illustrative composite from
`docs/v521_before_after_walkthrough.md`, not a real pet or shelter outcome. Every number spoken or shown is quoted
from `writeup/WRITEUP_V521_DRAFT.md` or that walkthrough, and `scripts/v521_demo_video_pack.py check` fails if a
spoken or on-screen number is not found there, if a pinned metric drifts, if the cut runs past 180 s, if a shot
overlaps the previous one or if the narration leaves the 120-165 words-per-minute band.

## Links

Only these two links appear in the video (as text on the end card), both copied from the v5.2.1 Writeup draft:

- Live app: https://luohu-arch.github.io/petfinder-ai-fur-good/v52/
- Kaggle CPU notebook: https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro

## Storyboard

| Shot | Start (s) | End (s) | Chapter | Visual |
|---|---:|---:|---|---|
| S00 | 0.0 | 3.0 | title | Title card: AI Fur Good v5.2.1, academic entry, and an "All examples synthetic" badge, dark text on a light background. |
| S01 | 3.0 | 16.5 | hook | Impact tab: the 28% base rate and the top 20% capture bar, numbers from Writeup section 1. |
| S02 | 16.5 | 36.5 | live_scoring | Single Listing tab with the synthetic adult dog (1 photo, three-word caption); the card opens in band R3 with the red banner. |
| S03 | 36.5 | 51.5 | live_scoring | Same card after photos 1 -> 3 and the fuller description: R2 amber banner, then the campaign draft with its demo watermark and RM0 raised. |
| S04 | 51.5 | 69.5 | poster | The v5.2.1 poster in square and story sizes, switched EN -> BM -> ZH; a screen reader reads the localised title. |
| S05 | 69.5 | 89.5 | edge_photo | Studio enhancer: a dark, off-centre placeholder photo brightened with the keyboard slider and cropped; the score card beside it does not change. |
| S06 | 89.5 | 112.5 | held_back | Evidence tab: the three-row Tried and held back table. |
| S07 | 112.5 | 128.5 | cost_ledger | Cost ledger card per 1,000 listings; the Evidence tab live check shows 0 requests to other websites. |
| S08 | 128.5 | 141.5 | judge_leap | Side by side: the v5.2 Writeup opening and the v5.2.1 draft opening, then the walkthrough table and the bundle hash bf84f90a4bc8. |
| S09 | 141.5 | 161.5 | pilot | Pilot timeline: weeks left to right, the tool switched on in steps, labelled pre-registered, not yet run. |
| S10 | 161.5 | 172.5 | close | End card: repository name, the two links as text, MIT and CC BY 4.0, and the synthetic-voice disclosure. |

## Narration and on-screen text

### S00 (0.0-3.0 s, title)

Narration: (silent)

On screen: AI Fur Good v5.2.1 | Academic entry | All examples synthetic

### S01 (3.0-16.5 s, hook)

Narration: In the PetFinder training data, 28% of listings were not adopted within 100 days. If volunteers work the top 20% of our estimates first, that group holds 42.3% of all 100+ day waits.

On screen: 4,197 of 14,993 listings (28%) not adopted within 100 days | Top 20% holds 42.3% of 100+ day waits (2.117x random)

### S02 (16.5-36.5 s, live_scoring)

Narration: This is the live app. A volunteer enters one synthetic listing: an adult dog, one photo, and the caption Dog for adoption. On the volunteer's own device, the card shows a 61% chance of a 100+ day wait, band R3, with an icon and text, never colour alone.

On screen: Illustrative composite, not a real pet | 61% chance of a 100+ day wait | Band R3

### S03 (36.5-51.5 s, live_scoring)

Narration: Add two more photos and a fuller, accurate description: 53%, band R2, still flagged. The app drafts a watermarked spay or neuter campaign, RM250, illustrative. The shelter sets the real amount, and nothing is published automatically.

On screen: 53%, band R2, still flagged | Draft: spay/neuter RM250 (illustrative) | Watermarked, never auto-published

### S04 (51.5-69.5 s, poster)

Narration: One tap builds an urgent adoption and fundraising poster in English, Bahasa Melayu and Simplified Chinese, with a care fund line in all three. It is an accessible image with a localised title and WCAG contrast. Malay and Chinese strings still need native-speaker review.

On screen: EN | BM | ZH poster | Care fund line in all three languages | Accessible image, localised title | BM and ZH: native-speaker review pending

### S05 (69.5-89.5 s, edge_photo)

Narration: Edge case: a dark, off-centre phone photo. The Studio slider brightens it and a crop frames the pet. But the model counts photos and never sees pixels, so we claim zero effect from photo edits. Going from one to three photos alone lowers the estimate by 4.7 points.

On screen: The model reads the photo count, never the pixels | Pixel-edit effect: 0 | Photos 1 -> 3 alone: -4.7 pp

### S06 (89.5-112.5 s, held_back)

Narration: We also show what we held back, each rule written before it ran. Track A calibration chose identity on every fold, slope 1.169. The v5.3 boost won 4 of 5 folds for the teacher, only 2 for the student. The v5.3.1 aligned teacher reached 3 of 5 on both seeds. Neither exported a single byte.

On screen: Track A nested calibration: slope 1.169, ECE 0.0161, not shipped | v5.3 GroupCV: teacher 4/5, student 2/5, HOLD_CV_GATE, 0 export bytes | v5.3.1: 3/5 on seeds 42 and 20261227, HOLD_V531_GATE, 0 export bytes

### S07 (112.5-128.5 s, cost_ledger)

Narration: Per 1,000 listings scored: zero GPU hours, zero server inference, and $0 hosting on GitHub Pages; a paid CDN would cost $0.0847 per 1,000 monthly users. The similar-text check hashed 15,000 synthetic listings in a median of 119.8 milliseconds.

On screen: Per 1,000 listings: 0 GPU hours | $0 server inference (on-device) | $0 hosting (GitHub Pages) | Paid CDN: $0.0847 per 1,000 monthly users | 15,000 listings hashed in 119.8 ms (median)

### S08 (128.5-141.5 s, judge_leap)

Narration: What changed in v5.2.1, with zero retraining: the Writeup opens with the shelter outcome, the held-back table is pre-registered, the poster is accessible, and the walkthrough is machine-checked against the frozen bundle.

On screen: v5.2.1: 0 retraining | Bundle bf84f90a4bc8 unchanged since v5.1 | Opening, held-back table, poster, walkthrough

### S09 (141.5-161.5 s, pilot)

Narration: The pilot protocol is pre-registered and not yet run. A consenting shelter flags each week's R2 and R3 listings, and the tool switches on in a stepped rollout, so earlier weeks are the comparison. The primary metric is days to adoption, shelter-reported. No personal data leaves the shelter.

On screen: Pre-registered, not yet run | Stepped rollout | Primary metric: days to adoption (shelter-reported) | No personal data leaves the shelter

### S10 (161.5-172.5 s, close)

Narration: Every entry shown is synthetic. MIT code, a CPU notebook that rebuilds the bundle, and honest numbers. The narration is an offline synthetic voice. Thank you.

On screen: MIT code, CC BY 4.0 text | Kaggle CPU notebook rebuilds the bundle | Narration: offline synthetic voice (Kokoro-82M, Apache-2.0)

## Machine-checked shot list

The JSON below is the source of truth. The storyboard table and the per-shot text above must match it exactly.
Times are seconds with one decimal; shots run in order and never overlap.

```json
{
 "schema": "petfinder-v521-demo-video-script/1",
 "title": "AI Fur Good v5.2.1 demo",
 "shots": [
  {"id": "S00", "chapter": "title", "start": "0.0", "end": "3.0", "visual": "Title card: AI Fur Good v5.2.1, academic entry, and an \"All examples synthetic\" badge, dark text on a light background.", "onscreen": "AI Fur Good v5.2.1 | Academic entry | All examples synthetic", "narration": ""},
  {"id": "S01", "chapter": "hook", "start": "3.0", "end": "16.5", "visual": "Impact tab: the 28% base rate and the top 20% capture bar, numbers from Writeup section 1.", "onscreen": "4,197 of 14,993 listings (28%) not adopted within 100 days | Top 20% holds 42.3% of 100+ day waits (2.117x random)", "narration": "In the PetFinder training data, 28% of listings were not adopted within 100 days. If volunteers work the top 20% of our estimates first, that group holds 42.3% of all 100+ day waits."},
  {"id": "S02", "chapter": "live_scoring", "start": "16.5", "end": "36.5", "visual": "Single Listing tab with the synthetic adult dog (1 photo, three-word caption); the card opens in band R3 with the red banner.", "onscreen": "Illustrative composite, not a real pet | 61% chance of a 100+ day wait | Band R3", "narration": "This is the live app. A volunteer enters one synthetic listing: an adult dog, one photo, and the caption Dog for adoption. On the volunteer's own device, the card shows a 61% chance of a 100+ day wait, band R3, with an icon and text, never colour alone."},
  {"id": "S03", "chapter": "live_scoring", "start": "36.5", "end": "51.5", "visual": "Same card after photos 1 -> 3 and the fuller description: R2 amber banner, then the campaign draft with its demo watermark and RM0 raised.", "onscreen": "53%, band R2, still flagged | Draft: spay/neuter RM250 (illustrative) | Watermarked, never auto-published", "narration": "Add two more photos and a fuller, accurate description: 53%, band R2, still flagged. The app drafts a watermarked spay or neuter campaign, RM250, illustrative. The shelter sets the real amount, and nothing is published automatically."},
  {"id": "S04", "chapter": "poster", "start": "51.5", "end": "69.5", "visual": "The v5.2.1 poster in square and story sizes, switched EN -> BM -> ZH; a screen reader reads the localised title.", "onscreen": "EN | BM | ZH poster | Care fund line in all three languages | Accessible image, localised title | BM and ZH: native-speaker review pending", "narration": "One tap builds an urgent adoption and fundraising poster in English, Bahasa Melayu and Simplified Chinese, with a care fund line in all three. It is an accessible image with a localised title and WCAG contrast. Malay and Chinese strings still need native-speaker review."},
  {"id": "S05", "chapter": "edge_photo", "start": "69.5", "end": "89.5", "visual": "Studio enhancer: a dark, off-centre placeholder photo brightened with the keyboard slider and cropped; the score card beside it does not change.", "onscreen": "The model reads the photo count, never the pixels | Pixel-edit effect: 0 | Photos 1 -> 3 alone: -4.7 pp", "narration": "Edge case: a dark, off-centre phone photo. The Studio slider brightens it and a crop frames the pet. But the model counts photos and never sees pixels, so we claim zero effect from photo edits. Going from one to three photos alone lowers the estimate by 4.7 points."},
  {"id": "S06", "chapter": "held_back", "start": "89.5", "end": "112.5", "visual": "Evidence tab: the three-row Tried and held back table.", "onscreen": "Track A nested calibration: slope 1.169, ECE 0.0161, not shipped | v5.3 GroupCV: teacher 4/5, student 2/5, HOLD_CV_GATE, 0 export bytes | v5.3.1: 3/5 on seeds 42 and 20261227, HOLD_V531_GATE, 0 export bytes", "narration": "We also show what we held back, each rule written before it ran. Track A calibration chose identity on every fold, slope 1.169. The v5.3 boost won 4 of 5 folds for the teacher, only 2 for the student. The v5.3.1 aligned teacher reached 3 of 5 on both seeds. Neither exported a single byte."},
  {"id": "S07", "chapter": "cost_ledger", "start": "112.5", "end": "128.5", "visual": "Cost ledger card per 1,000 listings; the Evidence tab live check shows 0 requests to other websites.", "onscreen": "Per 1,000 listings: 0 GPU hours | $0 server inference (on-device) | $0 hosting (GitHub Pages) | Paid CDN: $0.0847 per 1,000 monthly users | 15,000 listings hashed in 119.8 ms (median)", "narration": "Per 1,000 listings scored: zero GPU hours, zero server inference, and $0 hosting on GitHub Pages; a paid CDN would cost $0.0847 per 1,000 monthly users. The similar-text check hashed 15,000 synthetic listings in a median of 119.8 milliseconds."},
  {"id": "S08", "chapter": "judge_leap", "start": "128.5", "end": "141.5", "visual": "Side by side: the v5.2 Writeup opening and the v5.2.1 draft opening, then the walkthrough table and the bundle hash bf84f90a4bc8.", "onscreen": "v5.2.1: 0 retraining | Bundle bf84f90a4bc8 unchanged since v5.1 | Opening, held-back table, poster, walkthrough", "narration": "What changed in v5.2.1, with zero retraining: the Writeup opens with the shelter outcome, the held-back table is pre-registered, the poster is accessible, and the walkthrough is machine-checked against the frozen bundle."},
  {"id": "S09", "chapter": "pilot", "start": "141.5", "end": "161.5", "visual": "Pilot timeline: weeks left to right, the tool switched on in steps, labelled pre-registered, not yet run.", "onscreen": "Pre-registered, not yet run | Stepped rollout | Primary metric: days to adoption (shelter-reported) | No personal data leaves the shelter", "narration": "The pilot protocol is pre-registered and not yet run. A consenting shelter flags each week's R2 and R3 listings, and the tool switches on in a stepped rollout, so earlier weeks are the comparison. The primary metric is days to adoption, shelter-reported. No personal data leaves the shelter."},
  {"id": "S10", "chapter": "close", "start": "161.5", "end": "172.5", "visual": "End card: repository name, the two links as text, MIT and CC BY 4.0, and the synthetic-voice disclosure.", "onscreen": "MIT code, CC BY 4.0 text | Kaggle CPU notebook rebuilds the bundle | Narration: offline synthetic voice (Kokoro-82M, Apache-2.0)", "narration": "Every entry shown is synthetic. MIT code, a CPU notebook that rebuilds the bundle, and honest numbers. The narration is an offline synthetic voice. Thank you."}
 ],
 "judge_leap": {"rubric_before": 79, "rubric_after_low": 86, "rubric_after_high": 89, "kind": "internal self-assessed rubric estimate, not a measured metric", "shown_in_video": false}
}
```

## Judge-leap note (internal, never shown in the video)

Our own rubric read of v5.2 was 79/100, and we estimate 86-89 for v5.2.1 with zero retraining. That is an internal,
self-assessed estimate, not a measured metric, so the video never states a score: chapter `judge_leap` (S08) names
only the concrete changes (outcome-first opening, pre-registered held-back table, accessible trilingual poster,
machine-checked walkthrough). Moving above that range needs a real shelter pilot, which the stepped protocol in S09
describes and which has not been run.

## Offline assembly recipe

Work in a fresh temporary directory outside the repository; nothing below writes into the checkout, and the finished
video is never committed. The owner records the screen clips from the live app by hand (no automation, no scraping).

```sh
WORK="$(mktemp -d)"
python3 scripts/v521_demo_video_pack.py check --repo-root .
python3 scripts/v521_demo_video_pack.py manifest --repo-root . --out "$WORK/manifest.json"
python3 scripts/v521_demo_video_pack.py srt --repo-root . --out "$WORK/captions.srt"

# 1. Narration: with the same local, offline Kokoro-82M (Apache-2.0) setup as the v5.2 video, one fixed voice and
#    speed, write "$WORK/S01.wav" ... "$WORK/S10.wav" from each shot's "narration" in manifest.json.
#    Then pad or cut every WAV to its shot's "duration" (S01 shown; repeat per shot):
ffmpeg -i "$WORK/S01.wav" -af apad -t 13.5 -ar 24000 -ac 1 "$WORK/S01_fit.wav"
ffmpeg -f lavfi -i anullsrc=r=24000:cl=mono -t 3.0 "$WORK/S00_fit.wav"

# 2. Video: trim each owner-recorded clip "$WORK/raw_S01.mov" ... to its duration (S01 shown):
ffmpeg -i "$WORK/raw_S01.mov" -t 13.5 -an -vf scale=1920:1080,fps=30 -c:v libx264 -pix_fmt yuv420p "$WORK/S01.mp4"

# 3. Join in shot order, add audio, burn in the captions and cap the length:
printf "file '%s'\n" "$WORK"/S??.mp4 > "$WORK/video.txt"
printf "file '%s'\n" "$WORK"/S??_fit.wav > "$WORK/audio.txt"
ffmpeg -f concat -safe 0 -i "$WORK/video.txt" -c copy "$WORK/video.mp4"
ffmpeg -f concat -safe 0 -i "$WORK/audio.txt" -c copy "$WORK/audio.wav"
ffmpeg -i "$WORK/video.mp4" -i "$WORK/audio.wav" -vf "subtitles=$WORK/captions.srt" -c:v libx264 -c:a aac -t 172.5 "$WORK/v521_demo.mp4"
ffprobe -v error -show_entries format=duration -of csv=p=0 "$WORK/v521_demo.mp4"
```

The last command must print a value of at most 180. The narration voice is disclosed on the end card (S10), as the
v5.2.1 Writeup draft states.
