# kaggle-ops

Clean, reproducible, compliance-first workspace for Kaggle prize competitions.

## Active Competition

- **[PetFinder.my - AI Fur Good](competitions/petfinder-ai-fur-good/)**:
  - **Live Demo v5.2 (GitHub Pages)**: https://luohu-arch.github.io/petfinder-ai-fur-good/v52/ (`/v51/` and `/v5/` stay live for rollback; site root `/` stays the v4.1 classic page)
  - **v5.2 Demo Video (1080p, offline neural voice, YouTube Unlisted)**: [[PENDING_V52_VIDEO_URL]]
  - [v5.2 Write-up](competitions/petfinder-ai-fur-good/writeup/WRITEUP_V52.md)
  - **Live Demo v5.1 (GitHub Pages)**: https://luohu-arch.github.io/petfinder-ai-fur-good/v51/ (`/v5/` stays live for rollback; site root `/` stays the v4.1 classic page)
  - **v5.1 Demo Video (1080p, YouTube Unlisted)**: https://youtu.be/rQQIAKekwXc
  - **Public Kaggle Notebook (v5.1, CPU only, 0 GPU)**: https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro
  - **Public Kaggle Dataset (v5.1 source)**: https://www.kaggle.com/datasets/kaee0088/petfinder-fur-good-v51-src
  - [v5.1 Write-up](competitions/petfinder-ai-fur-good/writeup/WRITEUP_V51.md)
  - **Live Demo v5 (GitHub Pages)**: https://luohu-arch.github.io/petfinder-ai-fur-good/v5/ (site root `/` stays the v4.1 classic page for rollback)
  - **Public Kaggle Notebook (v5, CPU only, 0 GPU)** (`NB_URL`): https://www.kaggle.com/code/kaee0088/petfinder-v5-cpu-repro
  - **v5 Demo Video (1080p, offline TTS, YouTube Unlisted)** (`YT_URL`): https://youtu.be/d-c_Busf5Fs
  - [v5 Write-up](competitions/petfinder-ai-fur-good/writeup/WRITEUP_V5.md)
  - **Public Repository**: https://github.com/luohu-arch/petfinder-ai-fur-good
  - **Kaggle Notebook (legacy v4 Micro-CNN Student, T4 x2; "private-eval" in its URL is only a historical name)**: https://www.kaggle.com/code/kaee0088/petfinder-v3-t4-private-eval
  - **v4.1 Demo Video (2m30s, YouTube Unlisted)**: https://youtu.be/Y35bec1mdpA
  - **Kaggle Writeup** (submitted; checked so far only in the author's own logged-in view. Kaggle may show a hackathon writeup only to its authors and the hosts until the deadline, so logged-out visitors can get a 404 before then. An anonymous re-check is planned for 2027-03-01. The write-up text is in this repo, linked above): https://www.kaggle.com/competitions/petfinder-ai-fur-good/writeups/ai-fur-good-classical-ml-optimizer
  - [Verified Rules Checklist](competitions/petfinder-ai-fur-good/rules-check.md)
  - [System & Cost Architecture](competitions/petfinder-ai-fur-good/ARCHITECTURE.md)
  - [Historical Dataset Setup Guide](competitions/petfinder-ai-fur-good/scripts/DATA_SETUP.md)
  - [Offline ML Pipeline (`src/model_pipeline.py`)](competitions/petfinder-ai-fur-good/src/model_pipeline.py)
  - [1,000-MAU Cost & Margin Calculator (`src/cost_model.py`)](competitions/petfinder-ai-fur-good/src/cost_model.py)
  - [Static Weight & Cost Exporter (`src/export_weights.py`)](competitions/petfinder-ai-fur-good/src/export_weights.py)
  - [Static Web Prototype (`web/`)](competitions/petfinder-ai-fur-good/web/README.md)
  - [Runnable Kaggle Notebook (`notebooks/petfinder_ai_fur_good_pipeline.ipynb`)](competitions/petfinder-ai-fur-good/notebooks/petfinder_ai_fur_good_pipeline.ipynb)
  - [v4 Micro-CNN Student T4 x2 Notebook (experimental, fail-closed gate)](competitions/petfinder-ai-fur-good/notebooks/petfinder_v4_micro_cnn_student_t4.ipynb) and [v4 design & promotion gate](competitions/petfinder-ai-fur-good/docs/v4_design_and_gate.md)
  - [Writeup Draft (<=1,500 words)](competitions/petfinder-ai-fur-good/docs/writeup_draft.md)
  - [Demo Video Script (<=3 min)](competitions/petfinder-ai-fur-good/docs/demo_video_script.md)

## Quickstart

All Week-1 code runs offline using Python 3.9+ standard library (with optional
`numpy`/`scikit-learn` acceleration if installed).

```sh
# 1. Run the full offline test suite
python3 -m unittest discover -s competitions/petfinder-ai-fur-good/tests -v

# 2. Smoke-test the ML pipeline (automatically uses data/raw/train.csv when
#    present, or falls back to a clearly tagged synthetic verification fixture)
python3 competitions/petfinder-ai-fur-good/src/model_pipeline.py

# 3. Generate the 1,000-MAU operating cost vs fundraising margin breakdown
python3 competitions/petfinder-ai-fur-good/src/cost_model.py
```

## Compliance & Licensing

- Read [AGENTS.md](AGENTS.md) before making any changes.
- Zero live scraping, zero automated logins/submissions, zero secrets or PII in
  version control.
- Code is licensed under the [MIT License](LICENSE). Competition Writeups and
  documentation are intended for **CC BY 4.0**.
