# v5.2.1 before/after walkthrough: one listing, three live `/v52/` states

Academic entry `luohu-arch`. Default-off v5.2.1 candidate material: nothing under `web/` changes, and this page is
not linked from the live app, the v5.2 Writeup or the video. 0 GPU, 0 network, $0.

**This is an illustrative composite, not a real pet or shelter outcome.** The listing below is synthetic. It starts
from the app's own urgent demo listing (`URGENT_SAMPLE` in `web/v52/app_v52.js`, opened with `?sample=urgent`) and
changes three fields (age 48 months, medium size, Kuala Lumpur) so that it opens in band R3. Nobody adopted this dog,
and no shelter reported any outcome for it.

Every number on this page is what the live v5.2 code prints for the frozen model bundle `bf84f90a4bc8`
(249,087 B, unchanged since v5.1): `listingModel` (the shelter-free single-listing heads), `bandFor` and `draftFor`
from `web/v52/app_v52.js` and `web/v51/urgent_rescue_tier.js`. `tests/test_v521_poster.mjs` re-scores each state
from the bundle and fails if any value in the table or in the JSON block below drifts.

## The three states

| State | What the volunteer sees | Over a month (p30) | 100+ days (p100) | Band |
|---|---|---:|---:|---|
| (a) Urgent card | 1 photo, the three-word description "Dog for adoption.", not vaccinated, not dewormed, not sterilised | 81% (0.8130) | 61% (0.6089) | R3, red banner; within 0.02 of the R2/R3 line, so the card also names R2 |
| (b) Gaps fixed | Photos 1 -> 3, the shelter's vaccination and deworming recorded in the form, description rewritten to say so | 81% (0.8053) | 53% (0.5298) | R2, amber banner (still urgent) |
| (c) Campaign draft | Draft for the R2 listing, which is still not sterilised: tier "Spay / neuter", goal RM250 | n/a | n/a | Draft only, demo badge and watermark, raised RM0 |

Change from (a) to (b): the 100+ day estimate falls by 7.9 percentage points (0.6089 -> 0.5298) and the band moves
from R3 to R2. The over-a-month estimate barely moves (0.8130 -> 0.8053). The listing is still flagged, which is the
honest message: fixing the listing helps, and the dog still needs a campaign.

### Where the change comes from (each edit scored alone on the same bundle)

| Edit from state (a) | p100 | Change |
|---|---:|---:|
| Photos 1 -> 3 only | 0.5614 | -4.7 pp |
| Vaccination and deworming recorded, description unchanged | 0.6112 | +0.2 pp |
| Vaccination and deworming recorded and described | 0.5563 | -5.3 pp |
| All of state (b) | 0.5298 | -7.9 pp |

The model reads the photo **count**, never the pixels. Brightening, cropping or warming a photo in the Studio's
enhancer changes nothing the model sees, so this page claims **0** adoption effect from pixel edits. The only photo
effect here comes from the count going from 1 to 3. The edits are not additive, and recording the health fields
alone nudges the estimate up slightly; we show that rather than drop the row.

### State (c): the draft the app offers

`draftFor` picks the tier from the band and the listing's own fields. R2 and not sterilised gives the spay/neuter
tier: one line, RM250, labelled as an illustrative estimate that the shelter replaces with a vet quote. The draft has
status `draft`, `auto_publish: false`, a demo badge and watermark, raised RM0, a placeholder receipt and no payment
fields, and it passes the campaign rules C1-C7 with 0 errors. The line item currently reads "Cat spay surgery" for a
dog too (the app flags this as `dog_uses_cat_spay_key_until_dog_neuter_key`); a v5.2.1 string fix should add a dog
neuter label. Had the volunteer drafted at state (a), the R3 rule would have offered foster care: RM500 (two months
of foster board at RM200 and RM100 of supplies).

## Captions for the three screenshots

Screenshots are taken by the owner from the live `/v52/` page after launch; none is committed here. Suggested captions:

1. "(a) A thin synthetic listing opens in R3: 61% chance of a 100+ day wait. Illustrative composite, not a real pet."
2. "(b) Three photos and a fuller, accurate description: 53%, band R2. The model counts photos; it never sees pixels."
3. "(c) The suggested campaign is a watermarked draft (spay/neuter, RM250, illustrative). The shelter sets the real
   amount and nothing is published automatically."

## Machine-checked values

```json
{
  "schema": "furgood-v521-walkthrough/1",
  "bundle_sha256_12": "bf84f90a4bc8",
  "base": "URGENT_SAMPLE",
  "base_overrides": {"Age": "48", "MaturitySize": "2", "State": "41401"},
  "description_b": "Dog for adoption. Gentle, calm adult dog, good on a leash and quiet indoors. Vaccinated and dewormed at the shelter. Healthy and ready for a patient family.",
  "states": {
    "a": {"overrides": {}, "p30": 0.8130, "p100": 0.6089, "label30": "81%", "label100": "61%", "band": "R3", "near": ["R2", "R3"], "tier": "foster", "goal": "RM500"},
    "photos_only": {"overrides": {"PhotoAmt": "3"}, "p30": 0.8010, "p100": 0.5614, "band": "R2"},
    "health_only": {"overrides": {"Vaccinated": "1", "Dewormed": "1"}, "p30": 0.8197, "p100": 0.6112, "band": "R3"},
    "health_described": {"overrides": {"Vaccinated": "1", "Dewormed": "1", "Description": "@description_b"}, "p30": 0.8102, "p100": 0.5563, "band": "R2"},
    "b": {"overrides": {"PhotoAmt": "3", "Vaccinated": "1", "Dewormed": "1", "Description": "@description_b"}, "p30": 0.8053, "p100": 0.5298, "label30": "81%", "label100": "53%", "band": "R2", "near": [], "tier": "spay_neuter", "goal": "RM250"}
  },
  "pixel_edit_effect_pp": 0,
  "claim": "illustrative composite, not a real pet or shelter outcome"
}
```
