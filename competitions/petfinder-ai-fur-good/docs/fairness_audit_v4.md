# Subgroup Fairness & Calibration Audit (offline_audit)

- Data source: `kaggle_historical_csv` (14993 rows)
- Predictions: external OOF file oof_predictions.csv
- Overall: ROC-AUC 0.6907, Macro-F1 0.6449, Brier 0.2227, ECE 0.0146
- Guards: n >= 50 per group, >= 5 per class for ROC-AUC, 10-bin ECE, flags at AUC gap > 0.05 or ECE > 0.1

## species

AUC gap: 0.0177 | max ECE: 0.0189 | suppressed groups: 0 of 2

| Group | n | Slow rate | Mean pred | ROC-AUC | Macro-F1 | Brier | ECE | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Dog | 8132 | 0.5365 | 0.5319 | 0.6936 | 0.6453 | 0.2210 | 0.0189 | ok |
| Cat | 6861 | 0.4508 | 0.4505 | 0.6759 | 0.6317 | 0.2247 | 0.0114 | ok |

## breed_group

AUC gap: 0.0281 | max ECE: 0.0158 | suppressed groups: 0 of 2

| Group | n | Slow rate | Mean pred | ROC-AUC | Macro-F1 | Brier | ECE | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| mixed_or_cross | 8256 | 0.5383 | 0.5318 | 0.6968 | 0.6461 | 0.2199 | 0.0150 | ok |
| single_breed | 6737 | 0.4471 | 0.4492 | 0.6687 | 0.6274 | 0.2261 | 0.0158 | ok |

## breed1

AUC gap: 0.1086 | max ECE: 0.1464 | suppressed groups: 0 of 9

| Group | n | Slow rate | Mean pred | ROC-AUC | Macro-F1 | Brier | ECE | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Mixed Breed | 5927 | 0.5757 | 0.5421 | 0.7019 | 0.6488 | 0.2164 | 0.0351 | ok |
| Domestic Short Hair | 3634 | 0.4758 | 0.4582 | 0.6766 | 0.6350 | 0.2265 | 0.0244 | ok |
| other | 2846 | 0.4413 | 0.4957 | 0.6557 | 0.6179 | 0.2314 | 0.0544 | ok |
| Domestic Medium Hair | 1258 | 0.4285 | 0.4188 | 0.6986 | 0.6319 | 0.2168 | 0.0240 | ok |
| Tabby | 342 | 0.4532 | 0.4602 | 0.7148 | 0.6652 | 0.2159 | 0.0610 | ok |
| Domestic Long Hair | 296 | 0.3615 | 0.3804 | 0.6127 | 0.5718 | 0.2245 | 0.0578 | auc_below_overall_by_>0.05 |
| Siamese | 264 | 0.3447 | 0.4821 | 0.6320 | 0.6205 | 0.2363 | 0.1464 | auc_below_overall_by_>0.05, ece_>0.10 |
| Persian | 221 | 0.3258 | 0.4358 | 0.6062 | 0.5678 | 0.2282 | 0.1307 | auc_below_overall_by_>0.05, ece_>0.10 |
| Labrador Retriever | 205 | 0.4634 | 0.5246 | 0.6412 | 0.6193 | 0.2367 | 0.0639 | ok |

## age_band

AUC gap: 0.0498 | max ECE: 0.0796 | suppressed groups: 0 of 4

| Group | n | Slow rate | Mean pred | ROC-AUC | Macro-F1 | Brier | ECE | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 00-03m | 7952 | 0.4098 | 0.4090 | 0.6511 | 0.5840 | 0.2258 | 0.0138 | ok |
| 04-12m | 4259 | 0.5945 | 0.5915 | 0.6585 | 0.5846 | 0.2231 | 0.0128 | ok |
| 13-72m | 2518 | 0.5993 | 0.5943 | 0.7009 | 0.6369 | 0.2131 | 0.0380 | ok |
| 73m+ | 264 | 0.5909 | 0.5631 | 0.6993 | 0.6632 | 0.2156 | 0.0796 | ok |

## state

AUC gap: 0.1265 | max ECE: 0.1462 | suppressed groups: 5 of 14

| Group | n | Slow rate | Mean pred | ROC-AUC | Macro-F1 | Brier | ECE | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Selangor | 8714 | 0.4769 | 0.4887 | 0.6885 | 0.6416 | 0.2227 | 0.0159 | ok |
| Kuala Lumpur | 3845 | 0.5001 | 0.4967 | 0.6916 | 0.6481 | 0.2230 | 0.0253 | ok |
| Pulau Pinang | 843 | 0.5896 | 0.5064 | 0.7196 | 0.6601 | 0.2169 | 0.0840 | ok |
| Johor | 507 | 0.4635 | 0.5157 | 0.6874 | 0.6055 | 0.2241 | 0.0750 | ok |
| Perak | 420 | 0.6143 | 0.5464 | 0.6355 | 0.6272 | 0.2322 | 0.0798 | auc_below_overall_by_>0.05 |
| Negeri Sembilan | 253 | 0.5929 | 0.5100 | 0.7252 | 0.6937 | 0.2169 | 0.1060 | ece_>0.10 |
| Melaka | 137 | 0.6715 | 0.5495 | 0.6879 | 0.6547 | 0.2099 | 0.1462 | ece_>0.10 |
| Kedah | 110 | 0.5364 | 0.4809 | 0.6746 | 0.6265 | 0.2293 | 0.1046 | ece_>0.10 |
| Pahang | 85 | 0.4588 | 0.4040 | 0.7620 | 0.6637 | 0.2060 | 0.1391 | ece_>0.10 |
| Terengganu | 26 | n/a | n/a | n/a | n/a | n/a | n/a | insufficient_sample |
| Sabah | 22 | n/a | n/a | n/a | n/a | n/a | n/a | insufficient_sample |
| Kelantan | 15 | n/a | n/a | n/a | n/a | n/a | n/a | insufficient_sample |
| Sarawak | 13 | n/a | n/a | n/a | n/a | n/a | n/a | insufficient_sample |
| Labuan | 3 | n/a | n/a | n/a | n/a | n/a | n/a | insufficient_sample |

## rescuer_volume

AUC gap: 0.0713 | max ECE: 0.0603 | suppressed groups: 0 of 5

| Group | n | Slow rate | Mean pred | ROC-AUC | Macro-F1 | Brier | ECE | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 2-5 listings | 3836 | 0.4891 | 0.4906 | 0.6790 | 0.6349 | 0.2259 | 0.0188 | ok |
| 1 listing | 3783 | 0.5863 | 0.5260 | 0.6745 | 0.6313 | 0.2243 | 0.0603 | ok |
| 6-20 listings | 3015 | 0.4289 | 0.4680 | 0.6881 | 0.6451 | 0.2204 | 0.0443 | ok |
| 21-100 listings | 2725 | 0.4723 | 0.4902 | 0.7232 | 0.6715 | 0.2136 | 0.0402 | ok |
| 101+ listings | 1634 | 0.4786 | 0.4885 | 0.6519 | 0.6139 | 0.2308 | 0.0343 | ok |

