/* AI Fur Good v5.6 offline shelter workflow, first-load core (pure on-device; no network, no storage, no
   dynamic code, no timers). Poster drawing and wrapping are copied from the frozen v5.5 page. The triage list,
   the model wrapper and the optional tools are loaded on demand by lazy(), from a constant allowlist only. */
"use strict";
(function () {
  var I18N = /*I18N-BEGIN*/{
  "en": {
    "add_photo": "Add a photo",
    "badge_adopt": "Ready for adoption",
    "badge_fund": "Shelter fundraising [simulated]",
    "badge_label": "Badge",
    "badge_urgent": "Urgent: waiting over a month",
    "banner": "[simulated] Everything runs on this device. Photos are never uploaded and no money moves through this page.",
    "canvas_label": "Poster preview",
    "card_line": "{name}, {months} months, band {band} [simulated]",
    "dl_poster": "Download poster (PNG)",
    "extras_h": "4. Optional tools",
    "footer": "Contact {shelter} directly. Made offline with AI Fur Good.",
    "head_adopt": "Adopt {name}",
    "head_fund": "Help {shelter} care for {name}",
    "head_urgent": "{name} has waited over a month",
    "lang_label": "Language",
    "m11": "M11 native-speaker copy acceptance (field)",
    "model_absent": "Model not loaded yet.",
    "model_failed": "The model could not be loaded; bands use the synthetic age rule.",
    "model_loading": "Loading the on-device model.",
    "model_ready": "On-device model ready ({trees} trees). Bands are computed on synthetic inputs [simulated].",
    "nav_poster": "Poster",
    "nav_triage": "Open triage",
    "no_photo": "No photo yet: a placeholder is used.",
    "noscript": "This offline page needs JavaScript turned on in this browser. Nothing is sent anywhere.",
    "open_extras": "Open optional tools",
    "out_h": "3. Preview and download",
    "pet_name_label": "Pet name",
    "photo_bad": "This file is not a supported image (PNG, JPEG or WebP up to 20 MB).",
    "photo_h": "1. Photo (stays on this device)",
    "photo_label": "Choose a pet photo",
    "photo_ready": "Photo loaded on this device.",
    "poster_h": "2. Poster",
    "prefill_banner": "Prefilled from {id} [simulated]",
    "preset_ig_portrait": "Instagram portrait 1080 x 1350",
    "preset_ig_story": "Instagram story 1080 x 1920",
    "preset_label": "Size",
    "preset_wa_portrait": "WhatsApp portrait 1080 x 1350",
    "preset_wa_square": "WhatsApp square 1080 x 1080",
    "privacy": "Nothing leaves this device: no upload, no server, no tracking. Downloads are created in the browser.",
    "repro_bundle": "Model bundle (SHA-256 prefix, bytes)",
    "repro_groupcv": "v5.4 GroupCV ablation verdict",
    "repro_h": "6. Reproducibility card (pinned values only)",
    "repro_head4": "AUC of the 100+ day wait head (batch)",
    "repro_note": "Quoted from the frozen v5.2.2 bundle and Writeup and the v5.4 GroupCV report. Nothing here is recomputed and no new metric is introduced.",
    "repro_student_batch": "On-device student AUC (batch)",
    "repro_student_single": "On-device student AUC (single listing)",
    "repro_teacher": "Teacher AUC, waits over a month (out-of-fold, rescuer-disjoint folds)",
    "review_status": "Copy status: English is the source text.",
    "rotate_label": "Rotate",
    "sens_col_donors": "Donors",
    "sens_col_fees": "Fees (USD)",
    "sens_col_gross": "Gross (USD)",
    "sens_col_hosting": "Hosting (USD)",
    "sens_col_label": "Label",
    "sens_col_net": "Net to shelters (USD)",
    "sens_h": "5. Donor sensitivity per 1,000 monthly users [simulated]",
    "sens_note": "[simulated] Derived arithmetic only: no donation has been processed and this page never handles money. Fees and hosting follow the frozen cost summary; no sponsor match is assumed.",
    "shelter_label": "Shelter name",
    "showcase_h": "Showcase [simulated]",
    "showcase_note": "[simulated] Fixed demo rows, identical on every load.",
    "status_unmeasured": "UNMEASURED_PENDING_PILOT (not yet measured)",
    "stopwatch_h": "Manual stopwatch (this device only)",
    "sub_adopt": "Meet {name} at {shelter}.",
    "sub_fund": "Raised {raised} of {goal} [simulated]",
    "sub_urgent": "Please share: long-stay pets need extra reach.",
    "timer_clear": "Clear",
    "timer_idle": "Timer not running.",
    "timer_note": "Opt-in. Press start when you begin a poster and stop when it is done. The minutes are shown here only, are never stored or sent, and vanish on reload. If your shelter joined the pilot, copy the number into the weekly sheet by hand.",
    "timer_result": "Last poster took {minutes} min. Copy it by hand; it is not saved.",
    "timer_running": "Timer running.",
    "timer_start": "Start timer",
    "timer_stop": "Stop timer",
    "title": "AI Fur Good v5.6 offline shelter workflow",
    "to_poster": "Make poster",
    "triage_h": "Listings to promote first [simulated]",
    "triage_note": "Synthetic demo listings only (SIM-0001 to SIM-0012). Pick one to prefill the poster.",
    "typed_go": "Use typed listing",
    "typed_label": "Or type a pet name",
    "untranslated": "[untranslated]",
    "zoom_label": "Zoom"
  },
  "ms": {
    "add_photo": "Tambah foto",
    "badge_adopt": "Sedia untuk diambil",
    "badge_fund": "Kutipan dana pusat perlindungan [simulasi]",
    "badge_label": "Lencana",
    "badge_urgent": "Segera: menunggu lebih sebulan",
    "banner": "[simulasi] Semua berjalan pada peranti ini. Foto tidak pernah dimuat naik dan tiada wang bergerak melalui halaman ini.",
    "canvas_label": "Pratonton poster",
    "card_line": "{name}, {months} bulan, jalur {band} [simulasi]",
    "dl_poster": "Muat turun poster (PNG)",
    "extras_h": "4. Alat pilihan",
    "footer": "Hubungi {shelter} secara terus. Dibuat luar talian dengan AI Fur Good.",
    "head_adopt": "Ambil {name} sebagai ahli keluarga",
    "head_fund": "Bantu {shelter} menjaga {name}",
    "head_urgent": "{name} sudah menunggu lebih sebulan",
    "lang_label": "Bahasa",
    "m11": "M11 penerimaan teks oleh penutur asli (lapangan)",
    "model_absent": "Model belum dimuatkan.",
    "model_failed": "Model tidak dapat dimuatkan; jalur menggunakan peraturan umur sintetik.",
    "model_loading": "Memuatkan model pada peranti.",
    "model_ready": "Model pada peranti sedia ({trees} pokok). Jalur dikira pada input sintetik [simulasi].",
    "nav_poster": "Poster",
    "nav_triage": "Buka saringan",
    "no_photo": "Belum ada foto: pemegang tempat digunakan.",
    "noscript": "Halaman luar talian ini memerlukan JavaScript dihidupkan. Tiada apa-apa dihantar.",
    "open_extras": "Buka alat pilihan",
    "out_h": "3. Pratonton dan muat turun",
    "pet_name_label": "Nama haiwan",
    "photo_bad": "Fail ini bukan imej yang disokong (PNG, JPEG atau WebP hingga 20 MB).",
    "photo_h": "1. Foto (kekal pada peranti ini)",
    "photo_label": "Pilih foto haiwan",
    "photo_ready": "Foto dimuatkan pada peranti ini.",
    "poster_h": "2. Poster",
    "prefill_banner": "Diisi daripada {id} [simulasi]",
    "preset_ig_portrait": "Instagram potret 1080 x 1350",
    "preset_ig_story": "Instagram story 1080 x 1920",
    "preset_label": "Saiz",
    "preset_wa_portrait": "WhatsApp potret 1080 x 1350",
    "preset_wa_square": "WhatsApp segi empat 1080 x 1080",
    "privacy": "Tiada apa-apa meninggalkan peranti ini: tiada muat naik, tiada pelayan, tiada penjejakan. Muat turun dicipta dalam pelayar.",
    "repro_bundle": "Himpunan model (awalan SHA-256, bait)",
    "repro_groupcv": "Keputusan ablasi GroupCV v5.4",
    "repro_h": "6. Kad kebolehulangan (nilai yang dipin sahaja)",
    "repro_head4": "AUC kepala menunggu 100+ hari (kelompok)",
    "repro_note": "Dipetik daripada himpunan v5.2.2 dan Writeup yang dibekukan serta laporan GroupCV v5.4. Tiada apa-apa dikira semula dan tiada metrik baharu.",
    "repro_student_batch": "AUC pelajar pada peranti (kelompok)",
    "repro_student_single": "AUC pelajar pada peranti (satu senarai)",
    "repro_teacher": "AUC guru, menunggu lebih sebulan (luar lipatan, lipatan berasingan penyelamat)",
    "review_status": "NEEDS_NATIVE_REVIEW: teks Bahasa Melayu ini belum disemak oleh penutur asli.",
    "rotate_label": "Putar",
    "sens_col_donors": "Penderma",
    "sens_col_fees": "Yuran (USD)",
    "sens_col_gross": "Kasar (USD)",
    "sens_col_hosting": "Hos (USD)",
    "sens_col_label": "Label",
    "sens_col_net": "Bersih kepada pusat (USD)",
    "sens_h": "5. Kepekaan penderma bagi setiap 1,000 pengguna bulanan [simulated]",
    "sens_note": "[simulated] Aritmetik terbitan sahaja: tiada derma pernah diproses dan halaman ini tidak pernah mengendalikan wang. Yuran dan hos mengikut ringkasan kos yang dibekukan; tiada padanan penaja.",
    "shelter_label": "Nama pusat perlindungan",
    "showcase_h": "Pameran [simulasi]",
    "showcase_note": "[simulasi] Baris demo tetap, sama setiap kali dimuatkan.",
    "status_unmeasured": "UNMEASURED_PENDING_PILOT (belum diukur)",
    "stopwatch_h": "Jam randik manual (peranti ini sahaja)",
    "sub_adopt": "Temui {name} di {shelter}.",
    "sub_fund": "Terkumpul {raised} daripada {goal} [simulasi]",
    "sub_urgent": "Sila kongsi: haiwan yang lama menunggu perlukan lebih perhatian.",
    "timer_clear": "Kosongkan",
    "timer_idle": "Pemasa tidak berjalan.",
    "timer_note": "Pilihan sendiri. Tekan mula apabila anda mula membuat poster dan henti apabila siap. Minit hanya dipaparkan di sini, tidak pernah disimpan atau dihantar, dan hilang apabila halaman dimuat semula. Jika pusat anda menyertai rintis, salin nombor itu ke helaian mingguan dengan tangan.",
    "timer_result": "Poster terakhir mengambil {minutes} minit. Salin dengan tangan; ia tidak disimpan.",
    "timer_running": "Pemasa sedang berjalan.",
    "timer_start": "Mula pemasa",
    "timer_stop": "Henti pemasa",
    "title": "AI Fur Good v5.6 aliran kerja pusat perlindungan luar talian",
    "to_poster": "Buat poster",
    "triage_h": "Senarai untuk dipromosi dahulu [simulasi]",
    "triage_note": "Senarai demo sintetik sahaja (SIM-0001 hingga SIM-0012). Pilih satu untuk mengisi poster.",
    "typed_go": "Guna senarai yang ditaip",
    "typed_label": "Atau taip nama haiwan",
    "untranslated": "[belum diterjemah]",
    "zoom_label": "Zum"
  },
  "zh": {
    "add_photo": "\u6dfb\u52a0\u7167\u7247",
    "badge_adopt": "\u7b49\u5f85\u9886\u517b",
    "badge_fund": "\u6536\u5bb9\u6240\u52df\u6350 [\u6a21\u62df]",
    "badge_label": "\u5fbd\u7ae0",
    "badge_urgent": "\u7d27\u6025\uff1a\u5df2\u7b49\u5f85\u8d85\u8fc7\u4e00\u4e2a\u6708",
    "banner": "[\u6a21\u62df] \u4e00\u5207\u90fd\u5728\u672c\u8bbe\u5907\u4e0a\u8fd0\u884c\u3002\u7167\u7247\u7edd\u4e0d\u4e0a\u4f20\uff0c\u672c\u9875\u9762\u4e0d\u7ecf\u624b\u4efb\u4f55\u8d44\u91d1\u3002",
    "canvas_label": "\u6d77\u62a5\u9884\u89c8",
    "card_line": "{name}\uff0c{months} \u4e2a\u6708\uff0c\u7b49\u7ea7 {band} [\u6a21\u62df]",
    "dl_poster": "\u4e0b\u8f7d\u6d77\u62a5\uff08PNG\uff09",
    "extras_h": "4. \u53ef\u9009\u5de5\u5177",
    "footer": "\u8bf7\u76f4\u63a5\u8054\u7cfb {shelter}\u3002\u7531 AI Fur Good \u79bb\u7ebf\u5236\u4f5c\u3002",
    "head_adopt": "\u9886\u517b {name}",
    "head_fund": "\u5e2e\u52a9 {shelter} \u7167\u987e {name}",
    "head_urgent": "{name} \u5df2\u7b49\u5f85\u8d85\u8fc7\u4e00\u4e2a\u6708",
    "lang_label": "\u8bed\u8a00",
    "m11": "M11 \u6bcd\u8bed\u8005\u5bf9\u6587\u6848\u7684\u8ba4\u53ef\u5ea6\uff08\u5b9e\u5730\uff09",
    "model_absent": "\u6a21\u578b\u5c1a\u672a\u52a0\u8f7d\u3002",
    "model_failed": "\u6a21\u578b\u65e0\u6cd5\u52a0\u8f7d\uff1b\u7b49\u7ea7\u6539\u7528\u5408\u6210\u5e74\u9f84\u89c4\u5219\u3002",
    "model_loading": "\u6b63\u5728\u52a0\u8f7d\u8bbe\u5907\u7aef\u6a21\u578b\u3002",
    "model_ready": "\u8bbe\u5907\u7aef\u6a21\u578b\u5df2\u5c31\u7eea\uff08{trees} \u68f5\u6811\uff09\u3002\u7b49\u7ea7\u57fa\u4e8e\u5408\u6210\u8f93\u5165\u8ba1\u7b97 [\u6a21\u62df]\u3002",
    "nav_poster": "\u6d77\u62a5",
    "nav_triage": "\u6253\u5f00\u7b5b\u9009",
    "no_photo": "\u5c1a\u65e0\u7167\u7247\uff1a\u4f7f\u7528\u5360\u4f4d\u56fe\u3002",
    "noscript": "\u6b64\u79bb\u7ebf\u9875\u9762\u9700\u8981\u5728\u6d4f\u89c8\u5668\u4e2d\u542f\u7528 JavaScript\u3002\u4e0d\u4f1a\u53d1\u9001\u4efb\u4f55\u5185\u5bb9\u3002",
    "open_extras": "\u6253\u5f00\u53ef\u9009\u5de5\u5177",
    "out_h": "3. \u9884\u89c8\u4e0e\u4e0b\u8f7d",
    "pet_name_label": "\u5ba0\u7269\u540d\u5b57",
    "photo_bad": "\u8be5\u6587\u4ef6\u4e0d\u662f\u652f\u6301\u7684\u56fe\u7247\uff08PNG\u3001JPEG \u6216 WebP\uff0c\u6700\u5927 20 MB\uff09\u3002",
    "photo_h": "1. \u7167\u7247\uff08\u4ec5\u4fdd\u5b58\u5728\u672c\u8bbe\u5907\uff09",
    "photo_label": "\u9009\u62e9\u4e00\u5f20\u5ba0\u7269\u7167\u7247",
    "photo_ready": "\u7167\u7247\u5df2\u5728\u672c\u8bbe\u5907\u52a0\u8f7d\u3002",
    "poster_h": "2. \u6d77\u62a5",
    "prefill_banner": "\u5df2\u4ece {id} \u9884\u586b [\u6a21\u62df]",
    "preset_ig_portrait": "Instagram \u7ad6\u7248 1080 x 1350",
    "preset_ig_story": "Instagram \u5feb\u62cd 1080 x 1920",
    "preset_label": "\u5c3a\u5bf8",
    "preset_wa_portrait": "WhatsApp \u7ad6\u7248 1080 x 1350",
    "preset_wa_square": "WhatsApp \u65b9\u5f62 1080 x 1080",
    "privacy": "\u6240\u6709\u5185\u5bb9\u90fd\u4e0d\u4f1a\u79bb\u5f00\u672c\u8bbe\u5907\uff1a\u4e0d\u4e0a\u4f20\u3001\u65e0\u670d\u52a1\u5668\u3001\u65e0\u8ffd\u8e2a\u3002\u4e0b\u8f7d\u6587\u4ef6\u5728\u6d4f\u89c8\u5668\u4e2d\u751f\u6210\u3002",
    "repro_bundle": "\u6a21\u578b\u5305\uff08SHA-256 \u524d\u7f00\u3001\u5b57\u8282\u6570\uff09",
    "repro_groupcv": "v5.4 GroupCV \u6d88\u878d\u7ed3\u8bba",
    "repro_h": "6. \u53ef\u590d\u73b0\u6027\u5361\u7247\uff08\u4ec5\u5f15\u7528\u5df2\u56fa\u5b9a\u7684\u6570\u503c\uff09",
    "repro_head4": "100 \u5929\u4ee5\u4e0a\u7b49\u5f85\u6a21\u578b\u5934 AUC\uff08\u6279\u91cf\uff09",
    "repro_note": "\u5f15\u81ea\u51bb\u7ed3\u7684 v5.2.2 \u6a21\u578b\u5305\u3001Writeup \u4e0e v5.4 GroupCV \u62a5\u544a\u3002\u6b64\u5904\u4e0d\u91cd\u65b0\u8ba1\u7b97\uff0c\u4e5f\u4e0d\u5f15\u5165\u65b0\u6307\u6807\u3002",
    "repro_student_batch": "\u8bbe\u5907\u7aef\u5b66\u751f\u6a21\u578b AUC\uff08\u6279\u91cf\uff09",
    "repro_student_single": "\u8bbe\u5907\u7aef\u5b66\u751f\u6a21\u578b AUC\uff08\u5355\u6761\u5217\u8868\uff09",
    "repro_teacher": "\u6559\u5e08\u6a21\u578b AUC\uff0c\u7b49\u5f85\u8d85\u8fc7\u4e00\u4e2a\u6708\uff08\u6298\u5916\uff0c\u6309\u6551\u52a9\u8005\u5206\u6298\uff09",
    "review_status": "NEEDS_NATIVE_REVIEW\uff1a\u672c\u4e2d\u6587\u6587\u672c\u5c1a\u672a\u7ecf\u6bcd\u8bed\u8005\u5ba1\u6821\u3002",
    "rotate_label": "\u65cb\u8f6c",
    "sens_col_donors": "\u6350\u8d60\u8005",
    "sens_col_fees": "\u624b\u7eed\u8d39\uff08USD\uff09",
    "sens_col_gross": "\u603b\u989d\uff08USD\uff09",
    "sens_col_hosting": "\u6258\u7ba1\uff08USD\uff09",
    "sens_col_label": "\u6807\u7b7e",
    "sens_col_net": "\u6536\u5bb9\u6240\u51c0\u5f97\uff08USD\uff09",
    "sens_h": "5. \u6bcf 1,000 \u540d\u6708\u6d3b\u7528\u6237\u7684\u6350\u8d60\u8005\u654f\u611f\u5ea6 [simulated]",
    "sens_note": "[simulated] \u4ec5\u4e3a\u63a8\u5bfc\u7b97\u672f\uff1a\u4ece\u672a\u5904\u7406\u4efb\u4f55\u6350\u6b3e\uff0c\u672c\u9875\u4e5f\u4e0d\u7ecf\u624b\u8d44\u91d1\u3002\u8d39\u7528\u4e0e\u6258\u7ba1\u6210\u672c\u6309\u51bb\u7ed3\u7684\u6210\u672c\u6c47\u603b\u8ba1\u7b97\uff0c\u4e0d\u5047\u8bbe\u8d5e\u52a9\u914d\u6350\u3002",
    "shelter_label": "\u6536\u5bb9\u6240\u540d\u79f0",
    "showcase_h": "\u793a\u4f8b\u5c55\u793a [\u6a21\u62df]",
    "showcase_note": "[\u6a21\u62df] \u56fa\u5b9a\u7684\u6f14\u793a\u884c\uff0c\u6bcf\u6b21\u52a0\u8f7d\u90fd\u76f8\u540c\u3002",
    "status_unmeasured": "UNMEASURED_PENDING_PILOT\uff08\u5c1a\u672a\u6d4b\u91cf\uff09",
    "stopwatch_h": "\u624b\u52a8\u79d2\u8868\uff08\u4ec5\u9650\u672c\u8bbe\u5907\uff09",
    "sub_adopt": "\u5728 {shelter} \u8ba4\u8bc6 {name}\u3002",
    "sub_fund": "\u5df2\u7b79 {raised} / {goal} [\u6a21\u62df]",
    "sub_urgent": "\u8bf7\u8f6c\u53d1\uff1a\u4e45\u5f85\u9886\u517b\u7684\u5ba0\u7269\u9700\u8981\u66f4\u591a\u66dd\u5149\u3002",
    "timer_clear": "\u6e05\u9664",
    "timer_idle": "\u8ba1\u65f6\u5668\u672a\u8fd0\u884c\u3002",
    "timer_note": "\u81ea\u613f\u4f7f\u7528\u3002\u5f00\u59cb\u5236\u4f5c\u6d77\u62a5\u65f6\u6309\u5f00\u59cb\uff0c\u5b8c\u6210\u540e\u6309\u505c\u6b62\u3002\u5206\u949f\u6570\u53ea\u663e\u793a\u5728\u8fd9\u91cc\uff0c\u4e0d\u4f1a\u4fdd\u5b58\u6216\u53d1\u9001\uff0c\u5237\u65b0\u9875\u9762\u5373\u6d88\u5931\u3002\u5982\u679c\u8d35\u6536\u5bb9\u6240\u53c2\u4e0e\u8bd5\u70b9\uff0c\u8bf7\u624b\u52a8\u628a\u6570\u5b57\u6284\u5230\u6bcf\u5468\u7edf\u8ba1\u8868\u3002",
    "timer_result": "\u4e0a\u4e00\u5f20\u6d77\u62a5\u7528\u65f6 {minutes} \u5206\u949f\u3002\u8bf7\u624b\u52a8\u6284\u5f55\uff0c\u672c\u9875\u4e0d\u4fdd\u5b58\u3002",
    "timer_running": "\u8ba1\u65f6\u4e2d\u3002",
    "timer_start": "\u5f00\u59cb\u8ba1\u65f6",
    "timer_stop": "\u505c\u6b62\u8ba1\u65f6",
    "title": "AI Fur Good v5.6 \u79bb\u7ebf\u6536\u5bb9\u6240\u5de5\u4f5c\u6d41\u7a0b",
    "to_poster": "\u5236\u4f5c\u6d77\u62a5",
    "triage_h": "\u4f18\u5148\u63a8\u5e7f\u7684\u5217\u8868 [\u6a21\u62df]",
    "triage_note": "\u4ec5\u4e3a\u5408\u6210\u6f14\u793a\u5217\u8868\uff08SIM-0001 \u81f3 SIM-0012\uff09\u3002\u9009\u62e9\u4e00\u6761\u5373\u53ef\u9884\u586b\u6d77\u62a5\u3002",
    "typed_go": "\u4f7f\u7528\u8f93\u5165\u7684\u5217\u8868",
    "typed_label": "\u6216\u8f93\u5165\u5ba0\u7269\u540d\u5b57",
    "untranslated": "[\u672a\u7ffb\u8bd1]",
    "zoom_label": "\u7f29\u653e"
  }
}/*I18N-END*/;
  var PRESETS = /*PRESETS-BEGIN*/{"ig_portrait": {"h": 1350, "photo": 0.6, "platform": "instagram", "w": 1080}, "ig_story": {"h": 1920, "photo": 0.62, "platform": "instagram", "w": 1080}, "wa_portrait": {"h": 1350, "photo": 0.6, "platform": "whatsapp", "w": 1080}, "wa_square": {"h": 1080, "photo": 0.56, "platform": "whatsapp", "w": 1080}}/*PRESETS-END*/;
  var BADGES = /*BADGES-BEGIN*/{"adopt": {"accent": "#24584a", "bg": "#fdf6e3", "head": "head_adopt", "label": "badge_adopt", "sub": "sub_adopt"}, "fund": {"accent": "#7a3e9d", "bg": "#f4effa", "head": "head_fund", "label": "badge_fund", "sub": "sub_fund"}, "urgent": {"accent": "#b23a1f", "bg": "#fff1ec", "head": "head_urgent", "label": "badge_urgent", "sub": "sub_urgent"}}/*BADGES-END*/;
  var STEPS = /*STEPS-BEGIN*/[{"control": "to-poster", "event": "click", "kind": "class", "required": true}, {"control": "photo", "event": "change", "kind": "id", "required": true}, {"control": "dl-poster", "event": "click", "kind": "id", "required": true}]/*STEPS-END*/;
  var LAZY = /*LAZY-BEGIN*/["extras.js", "model_v51.js", "triage.js"]/*LAZY-END*/;
  Object.freeze(LAZY);
  var LOCALES = ["en", "ms", "zh"];
  var LANGS = { en: "en", ms: "ms", zh: "zh-Hans" };
  var MAX_BYTES = 20 * 1024 * 1024;
  var MAX_SIDE = 6000;
  var TYPES = ["image/png", "image/jpeg", "image/webp"];
  var DEMO_RAISED = 320;
  var DEMO_GOAL = 1000;
  /* In-memory state only: never written to storage, the address bar or another window. */
  var state = { locale: "en", view: "poster", model: "absent", listings: [], selected: null, prefill: null,
    img: null, pending_blob_url: null };
  var scripts = {};

  function $(id) {
    return document.getElementById(id);
  }

  function own(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
  }

  function clampInt(v, lo, hi, dflt) {
    var n = parseInt(v, 10);
    if (!isFinite(n)) {
      return dflt;
    }
    return Math.min(hi, Math.max(lo, n));
  }

  function cleanText(s, maxLen) {
    var out = "";
    var str = String(s || "");
    for (var i = 0; i < str.length && out.length < maxLen; i++) {
      var c = str.charCodeAt(i);
      if (c >= 32 && !(c >= 0x7f && c <= 0x9f) && c !== 0x061c && c !== 0x200e && c !== 0x200f &&
          !(c >= 0x2028 && c <= 0x202e) && !(c >= 0x2066 && c <= 0x2069)) {
        out += str.charAt(i);
      }
    }
    return out.trim();
  }

  /* Missing key: the English text plus a visible [untranslated] marker (never a blank). */
  function t(key) {
    var d = own(I18N, state.locale) ? I18N[state.locale] : I18N.en;
    if (own(d, key)) {
      return d[key];
    }
    return (own(I18N.en, key) ? I18N.en[key] : String(key)) + " [untranslated]";
  }

  function fill(tpl, vars) {
    return tpl.replace(/\{(name|shelter|raised|goal|id|trees|months|band|minutes)\}/g, function (m, k) {
      return own(vars, k) ? String(vars[k]) : m;
    });
  }

  function modelText() {
    var api = self.V56_TRIAGE;
    if (state.model === "ready" && api) {
      return fill(t("model_ready"), { trees: api.treeCount() });
    }
    return t("model_" + state.model);
  }

  function setModel(s) {
    if (s === "absent" || s === "loading" || s === "ready" || s === "failed") {
      state.model = s;
      $("model-status").textContent = modelText();
    }
  }

  function bannerText() {
    return state.prefill ? fill(t("prefill_banner"), { id: state.prefill.sim_id }) : "";
  }

  function applyLocale(loc) {
    if (LOCALES.indexOf(loc) < 0) {
      return;
    }
    state.locale = loc;
    document.documentElement.lang = LANGS[loc];
    var nodes = document.querySelectorAll("[data-i18n]");
    for (var i = 0; i < nodes.length; i++) {
      nodes[i].textContent = t(nodes[i].getAttribute("data-i18n"));
    }
    var aria = document.querySelectorAll("[data-i18n-aria]");
    for (var j = 0; j < aria.length; j++) {
      aria[j].setAttribute("aria-label", t(aria[j].getAttribute("data-i18n-aria")));
    }
    var btns = document.querySelectorAll("button.lang");
    for (var k = 0; k < btns.length; k++) {
      btns[k].setAttribute("aria-pressed", btns[k].getAttribute("data-locale") === loc ? "true" : "false");
    }
    $("photo-status").textContent = t(state.img ? "photo_ready" : "no_photo");
    $("model-status").textContent = modelText();
    $("prefill-banner").textContent = bannerText();
    rerenderLazy();
    render();
  }

  function rerenderLazy() {
    if (self.V56_TRIAGE && state.view === "triage") {
      self.V56_TRIAGE.render(api);
    }
    if (self.V56_EXTRAS && scripts["extras.js"] === "ok") {
      self.V56_EXTRAS.render(api);
    }
  }

  /* The one dynamic script loader: only the three constant file names of LAZY, each at most once. */
  function lazy(name, done) {
    if (LAZY.indexOf(name) < 0) {
      done(false);
      return;
    }
    var st = scripts[name];
    if (st === "ok" || st === "failed") {
      done(st === "ok");
      return;
    }
    if (st) {
      st.push(done);
      return;
    }
    var waiting = [done];
    scripts[name] = waiting;
    var s = document.createElement("script");
    var settle = function (ok) {
      scripts[name] = ok ? "ok" : "failed";
      for (var i = 0; i < waiting.length; i++) {
        waiting[i](ok);
      }
    };
    s.addEventListener("load", function () {
      settle(true);
    });
    s.addEventListener("error", function () {
      settle(false);
    });
    s.src = name;
    document.head.appendChild(s);
  }

  function showView(v) {
    state.view = v === "triage" ? "triage" : "poster";
    $("poster-view").hidden = state.view !== "poster";
    $("triage-view").hidden = state.view !== "triage";
    $("nav-poster").setAttribute("aria-selected", state.view === "poster" ? "true" : "false");
    $("nav-triage").setAttribute("aria-selected", state.view === "triage" ? "true" : "false");
  }

  function openTriage() {
    showView("triage");
    lazy("triage.js", function (ok) {
      if (!ok || !self.V56_TRIAGE) {
        setModel("failed");
        return;
      }
      self.V56_TRIAGE.render(api);
      if (state.model === "absent") {
        setModel("loading");
        lazy("model_v51.js", function (ok2) {
          setModel(ok2 && self.V56_TRIAGE.useModel(self.V56_MODEL) ? "ready" : "failed");
          self.V56_TRIAGE.render(api);
        });
      }
    });
  }

  function isListingId(s) {
    if (s === "TYPED-1") {
      return true;
    }
    if (typeof s !== "string" || s.length !== 8 || s.slice(0, 4) !== "SIM-") {
      return false;
    }
    for (var i = 4; i < 8; i++) {
      var c = s.charCodeAt(i);
      if (c < 48 || c > 57) {
        return false;
      }
    }
    var n = parseInt(s.slice(4), 10);
    return n >= 1 && n <= 12;
  }

  /* Step 1 of the flag -> poster hand-off: an in-memory function call (no URL, no storage, no messaging). */
  function prefill(listing) {
    if (!listing || !isListingId(listing.sim_id)) {
      return false;
    }
    var typed = listing.sim_id === "TYPED-1";
    var p = {
      v: 1,
      source: typed ? "typed" : "sim",
      sim_id: listing.sim_id,
      pet_name: cleanText(listing.pet_name, 16) || "Mochi",
      shelter: typed ? (cleanText(listing.shelter, 24) || "Demo Shelter") : "Demo Shelter",
      badge: listing.risk_band === "high" ? "urgent" : "adopt"
    };
    state.prefill = p;
    state.selected = p.sim_id;
    $("pet-name").value = p.pet_name;
    $("shelter").value = p.shelter;
    $("badge").value = p.badge;
    $("prefill-banner").textContent = bannerText();
    showView("poster");
    render();
    return true;
  }

  function useTyped() {
    var name = cleanText($("typed-name").value, 16);
    if (!name) {
      return;
    }
    prefill({ sim_id: "TYPED-1", pet_name: name, shelter: cleanText($("shelter").value, 24), risk_band: "mid" });
  }

  function edits() {
    var rot = clampInt($("rotate").value, 0, 270, 0);
    return { rot: rot - (rot % 90), zoom: clampInt($("zoom").value, 100, 300, 100) / 100, panx: 0, pany: 0 };
  }

  function rotatedSource(img, rot) {
    var w = img.naturalWidth;
    var h = img.naturalHeight;
    var s = Math.min(1, MAX_SIDE / Math.max(w, h));
    w = Math.max(1, Math.round(w * s));
    h = Math.max(1, Math.round(h * s));
    var c = document.createElement("canvas");
    var swap = rot === 90 || rot === 270;
    c.width = swap ? h : w;
    c.height = swap ? w : h;
    var g = c.getContext("2d");
    g.translate(c.width / 2, c.height / 2);
    g.rotate(rot * Math.PI / 180);
    g.drawImage(img, -w / 2, -h / 2, w, h);
    return c;
  }

  function cropRect(sw, sh, dw, dh, e) {
    var target = dw / dh;
    var cw = sw;
    var ch = sw / target;
    if (ch > sh) {
      ch = sh;
      cw = sh * target;
    }
    cw = cw / e.zoom;
    ch = ch / e.zoom;
    var cx = (sw - cw) / 2 * (1 + e.panx);
    var cy = (sh - ch) / 2 * (1 + e.pany);
    return { x: Math.max(0, cx), y: Math.max(0, cy), w: cw, h: ch };
  }

  function drawPhoto(g, x, y, w, h, e, placeholderColor) {
    if (!state.img) {
      g.fillStyle = "#e4e1da";
      g.fillRect(x, y, w, h);
      g.save();
      g.beginPath();
      g.rect(x, y, w, h);
      g.clip();
      g.strokeStyle = placeholderColor;
      g.lineWidth = 6;
      for (var s = -h; s < w; s += 60) {
        g.beginPath();
        g.moveTo(x + s, y + h);
        g.lineTo(x + s + h, y);
        g.stroke();
      }
      g.restore();
      g.fillStyle = placeholderColor;
      g.font = "bold 56px sans-serif";
      g.textAlign = "center";
      g.fillText(t("add_photo"), x + w / 2, y + h / 2);
      g.textAlign = "left";
      return;
    }
    var src = rotatedSource(state.img, e.rot);
    var r = cropRect(src.width, src.height, w, h, e);
    g.drawImage(src, r.x, r.y, r.w, r.h, x, y, w, h);
  }

  /* Break opportunities: after each space-terminated word and around every CJK (or wider) character, so ZH
     text wraps per character; surrogate pairs are never split. */
  function breakTokens(text) {
    var out = [];
    var cur = "";
    for (var i = 0; i < text.length; i++) {
      var ch = text.charAt(i);
      var c = text.charCodeAt(i);
      if (c >= 0xd800 && c <= 0xdbff && i + 1 < text.length) {
        ch = text.substr(i, 2);
        i++;
      }
      if (ch === " ") {
        out.push(cur + ch);
        cur = "";
      } else if (c >= 0x2e80) {
        if (cur) {
          out.push(cur);
        }
        out.push(ch);
        cur = "";
      } else {
        cur += ch;
      }
    }
    if (cur) {
      out.push(cur);
    }
    return out;
  }

  function hardSplit(g, tok, maxW) {
    var parts = [];
    var cur = "";
    for (var i = 0; i < tok.length; i++) {
      var ch = tok.charAt(i);
      var c = tok.charCodeAt(i);
      if (c >= 0xd800 && c <= 0xdbff && i + 1 < tok.length) {
        ch = tok.substr(i, 2);
        i++;
      }
      if (cur && g.measureText(cur + ch).width > maxW) {
        parts.push(cur);
        cur = ch;
      } else {
        cur += ch;
      }
    }
    if (cur) {
      parts.push(cur);
    }
    return parts;
  }

  function wrap(g, text, maxW, maxLines) {
    var toks = breakTokens(text);
    var lines = [];
    var cur = "";
    for (var i = 0; i < toks.length; i++) {
      var trial = cur + toks[i];
      if (cur.trim() && g.measureText(trial.trim()).width > maxW) {
        lines.push(cur.trim());
        cur = toks[i].replace(/^ +/, "");
      } else {
        cur = trial;
      }
      if (g.measureText(cur.trim()).width > maxW) {
        var parts = hardSplit(g, cur.trim(), maxW);
        for (var j = 0; j < parts.length - 1; j++) {
          lines.push(parts[j]);
        }
        cur = parts.length ? parts[parts.length - 1] : "";
      }
    }
    if (cur.trim()) {
      lines.push(cur.trim());
    }
    return lines.slice(0, maxLines);
  }

  function vars() {
    return {
      name: cleanText($("pet-name").value, 16) || "Mochi",
      shelter: cleanText($("shelter").value, 24) || "Demo Shelter",
      raised: String(DEMO_RAISED),
      goal: String(DEMO_GOAL),
      ratio: DEMO_RAISED / DEMO_GOAL
    };
  }

  function preset() {
    var k = $("preset").value;
    return own(PRESETS, k) ? PRESETS[k] : PRESETS.wa_portrait;
  }

  function badgeKey() {
    var k = $("badge").value;
    return own(BADGES, k) ? k : "adopt";
  }

  function textBottom(L, isFund) {
    var after = L.y0 + L.head.length * L.hl + L.sub.length * L.sl;
    return isFund ? after + 36 : after - L.sl + Math.round(L.ss * 0.3);
  }

  function layoutText(g, p, ph, b, v, isFund) {
    var maxW = p.w - 120;
    g.font = "30px sans-serif";
    var foot = wrap(g, fill(t("footer"), v), maxW, 2);
    var fy = p.h - 50 - (foot.length - 1) * 40;
    var limit = fy - 40;
    var scales = [1, 0.85, 0.72, 0.6];
    var L = null;
    for (var si = 0; si < scales.length; si++) {
      var s = scales[si];
      L = { hs: Math.round(68 * s), ss: Math.round(40 * s), hl: Math.round(80 * s), sl: Math.round(54 * s) };
      g.font = "bold " + L.hs + "px sans-serif";
      L.head = wrap(g, fill(t(b.head), v), maxW, 3);
      g.font = L.ss + "px sans-serif";
      L.sub = wrap(g, fill(t(b.sub), v), maxW, 3);
      L.y0 = ph + 20 + L.hs;
      if (textBottom(L, isFund) <= limit) {
        break;
      }
    }
    while (textBottom(L, isFund) > limit && L.sub.length > 1) {
      L.sub.pop();
    }
    while (textBottom(L, isFund) > limit && L.head.length > 1) {
      L.head.pop();
    }
    L.foot = foot;
    L.fy = fy;
    return L;
  }

  function composePoster(canvas) {
    var p = preset();
    var bk = badgeKey();
    var b = BADGES[bk];
    var v = vars();
    canvas.width = p.w;
    canvas.height = p.h;
    var g = canvas.getContext("2d");
    g.fillStyle = b.bg;
    g.fillRect(0, 0, p.w, p.h);
    var ph = Math.round(p.h * p.photo);
    drawPhoto(g, 0, 0, p.w, ph, edits(), b.accent);
    g.font = "bold 40px sans-serif";
    var label = t(b.label);
    var bw = Math.min(p.w - 80, g.measureText(label).width + 60);
    g.fillStyle = b.accent;
    g.fillRect(40, 40, bw, 72);
    g.fillStyle = "#ffffff";
    g.textBaseline = "middle";
    g.fillText(label, 70, 76, bw - 60);
    g.textBaseline = "alphabetic";
    var maxW = p.w - 120;
    var isFund = bk === "fund";
    var L = layoutText(g, p, ph, b, v, isFund);
    var y = L.y0;
    g.fillStyle = b.accent;
    g.font = "bold " + L.hs + "px sans-serif";
    for (var i = 0; i < L.head.length; i++) {
      g.fillText(L.head[i], 60, y, maxW);
      y += L.hl;
    }
    g.fillStyle = "#2b2b29";
    g.font = L.ss + "px sans-serif";
    for (var j = 0; j < L.sub.length; j++) {
      g.fillText(L.sub[j], 60, y, maxW);
      y += L.sl;
    }
    if (isFund) {
      g.fillStyle = "#dcd3e6";
      g.fillRect(60, y, maxW, 36);
      g.fillStyle = b.accent;
      g.fillRect(60, y, Math.round(maxW * v.ratio), 36);
    }
    g.fillStyle = "#4a4a48";
    g.font = "30px sans-serif";
    for (var k = 0; k < L.foot.length; k++) {
      g.fillText(L.foot[k], 60, L.fy + k * 40, maxW);
    }
  }

  function render() {
    composePoster($("canvas"));
  }

  /* The previous download link is revoked when the next download starts and on pagehide (no timer). */
  function revokePending() {
    if (state.pending_blob_url !== null) {
      URL.revokeObjectURL(state.pending_blob_url);
      state.pending_blob_url = null;
    }
  }

  function download(canvas, name) {
    revokePending();
    canvas.toBlob(function (blob) {
      if (!blob) {
        return;
      }
      var a = document.createElement("a");
      var href = URL.createObjectURL(blob);
      revokePending();
      state.pending_blob_url = href;
      a.href = href;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
    }, "image/png");
  }

  function onFile() {
    var f = $("photo").files && $("photo").files[0];
    if (!f) {
      return;
    }
    if (TYPES.indexOf(f.type) < 0 || f.size > MAX_BYTES) {
      $("photo-status").textContent = t("photo_bad");
      return;
    }
    var url = URL.createObjectURL(f);
    var img = new Image();
    img.onload = function () {
      URL.revokeObjectURL(url);
      if (!(img.naturalWidth > 0 && img.naturalHeight > 0)) {
        $("photo-status").textContent = t("photo_bad");
        return;
      }
      state.img = img;
      $("photo-status").textContent = t("photo_ready");
      render();
    };
    img.onerror = function () {
      URL.revokeObjectURL(url);
      $("photo-status").textContent = t("photo_bad");
    };
    img.src = url;
  }

  function openExtras() {
    lazy("extras.js", function (ok) {
      if (ok && self.V56_EXTRAS) {
        self.V56_EXTRAS.render(api);
      }
    });
  }

  var api = { t: t, fill: fill, el: $, cleanText: cleanText, prefill: prefill, state: state, steps: STEPS };

  function init() {
    var btns = document.querySelectorAll("button.lang");
    for (var i = 0; i < btns.length; i++) {
      btns[i].addEventListener("click", function (ev) {
        applyLocale(ev.currentTarget.getAttribute("data-locale"));
      });
    }
    $("nav-poster").addEventListener("click", function () {
      showView("poster");
    });
    $("nav-triage").addEventListener("click", openTriage);
    $("typed-go").addEventListener("click", useTyped);
    $("open-extras").addEventListener("click", openExtras);
    $("photo").addEventListener("change", onFile);
    var ids = ["rotate", "zoom", "preset", "badge", "pet-name", "shelter"];
    for (var j = 0; j < ids.length; j++) {
      $(ids[j]).addEventListener("input", render);
      $(ids[j]).addEventListener("change", render);
    }
    $("dl-poster").addEventListener("click", function () {
      var p = $("preset").value;
      download($("canvas"), "poster-" + (own(PRESETS, p) ? p : "wa_portrait") + "-" + state.locale + ".png");
    });
    self.addEventListener("pagehide", revokePending);
    showView("poster");
    applyLocale("en");
  }

  self.V56_CORE = api;
  document.addEventListener("DOMContentLoaded", init);
})();
