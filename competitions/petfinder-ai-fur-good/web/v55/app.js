/* AI Fur Good v5.5 offline shelter workflow (pure on-device; no network, no storage, no dynamic code).
   Poster and crop logic copied from the frozen v5.4 poster studio (not loaded at runtime). */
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
    "bright_label": "Brightness",
    "canvas_label": "Poster preview",
    "contrast_label": "Contrast",
    "dl_photo": "Download edited photo (PNG)",
    "dl_poster": "Download poster (PNG)",
    "footer": "Contact {shelter} directly. Made offline with AI Fur Good.",
    "goal_label": "Goal [simulated]",
    "head_adopt": "Adopt {name}",
    "head_fund": "Help {shelter} care for {name}",
    "head_urgent": "{name} has waited over a month",
    "lang_label": "Language",
    "m10": "M10 gifts the shelter links to posters (field)",
    "m11": "M11 native-speaker copy acceptance (field)",
    "m7": "M7 lab step count, photo to downloaded poster (required actions)",
    "m8": "M8 volunteer minutes per poster (field)",
    "m9": "M9 days to adoption for long-wait listings (field)",
    "no_photo": "No photo yet: a placeholder is used.",
    "out_h": "3. Preview and download",
    "panx_label": "Move left or right",
    "pany_label": "Move up or down",
    "pet_name_label": "Pet name",
    "photo_bad": "This file is not a supported image (PNG, JPEG or WebP up to 20 MB).",
    "photo_h": "1. Photo (stays on this device)",
    "photo_label": "Choose a pet photo",
    "photo_ready": "Photo loaded on this device.",
    "pilot_h": "7. Pilot status (pre-registered; nothing measured in the field yet)",
    "pilot_note": "Field metrics stay UNMEASURED_PENDING_PILOT until a consenting shelter completes a baseline period. The lab step count is a reproducible proxy, not volunteer time.",
    "poster_h": "2. Poster",
    "preset_ig_portrait": "Instagram portrait 1080 x 1350",
    "preset_ig_story": "Instagram story 1080 x 1920",
    "preset_label": "Size",
    "preset_wa_portrait": "WhatsApp portrait 1080 x 1350",
    "preset_wa_square": "WhatsApp square 1080 x 1080",
    "privacy": "Nothing leaves this device: no upload, no server, no tracking. Downloads are created in the browser.",
    "raised_label": "Raised so far [simulated]",
    "repro_bundle": "Model bundle (SHA-256 prefix, bytes)",
    "repro_groupcv": "v5.4 GroupCV ablation verdict",
    "repro_h": "6. Reproducibility card (pinned values only)",
    "repro_head4": "AUC of the 100+ day wait head (batch)",
    "repro_note": "Quoted from the frozen v5.2.2 bundle and Writeup and the v5.4 GroupCV report. Nothing here is recomputed and no new metric is introduced.",
    "repro_student_batch": "On-device student AUC (batch)",
    "repro_student_single": "On-device student AUC (single listing)",
    "repro_teacher": "Teacher AUC, waits over a month (out-of-fold, rescuer-disjoint folds)",
    "reset": "Reset photo edits",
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
    "status_lab": "MEASURED_LAB (lab proxy)",
    "status_unmeasured": "UNMEASURED_PENDING_PILOT (not yet measured)",
    "sub_adopt": "Meet {name} at {shelter}.",
    "sub_fund": "Raised {raised} of {goal} [simulated]",
    "sub_urgent": "Please share: long-stay pets need extra reach.",
    "timer_clear": "Clear",
    "timer_h": "4. Optional step timer (this device only)",
    "timer_idle": "Timer not running.",
    "timer_note": "Opt-in. Press start when you begin a poster and stop when it is done. The minutes are shown here only, are never stored or sent, and vanish on reload. If your shelter joined the pilot, copy the number into the weekly sheet by hand.",
    "timer_result": "Last poster took {minutes} min. Copy it by hand; it is not saved.",
    "timer_running": "Timer running.",
    "timer_start": "Start timer",
    "timer_stop": "Stop timer",
    "title": "AI Fur Good v5.5 offline shelter workflow",
    "zoom_label": "Zoom"
  },
  "ms": {
    "add_photo": "Tambah foto",
    "badge_adopt": "Sedia untuk diambil",
    "badge_fund": "Kutipan dana pusat perlindungan [simulasi]",
    "badge_label": "Lencana",
    "badge_urgent": "Segera: menunggu lebih sebulan",
    "banner": "[simulasi] Semua berjalan pada peranti ini. Foto tidak pernah dimuat naik dan tiada wang bergerak melalui halaman ini.",
    "bright_label": "Kecerahan",
    "canvas_label": "Pratonton poster",
    "contrast_label": "Kontras",
    "dl_photo": "Muat turun foto yang disunting (PNG)",
    "dl_poster": "Muat turun poster (PNG)",
    "footer": "Hubungi {shelter} secara terus. Dibuat luar talian dengan AI Fur Good.",
    "goal_label": "Sasaran [simulasi]",
    "head_adopt": "Ambil {name} sebagai ahli keluarga",
    "head_fund": "Bantu {shelter} menjaga {name}",
    "head_urgent": "{name} sudah menunggu lebih sebulan",
    "lang_label": "Bahasa",
    "m10": "M10 sumbangan yang dikaitkan oleh pusat dengan poster (lapangan)",
    "m11": "M11 penerimaan teks oleh penutur asli (lapangan)",
    "m7": "M7 kiraan langkah makmal, foto hingga poster dimuat turun (tindakan wajib)",
    "m8": "M8 minit sukarelawan bagi setiap poster (lapangan)",
    "m9": "M9 hari hingga diambil bagi senarai yang lama menunggu (lapangan)",
    "no_photo": "Belum ada foto: pemegang tempat digunakan.",
    "out_h": "3. Pratonton dan muat turun",
    "panx_label": "Gerak kiri atau kanan",
    "pany_label": "Gerak atas atau bawah",
    "pet_name_label": "Nama haiwan",
    "photo_bad": "Fail ini bukan imej yang disokong (PNG, JPEG atau WebP hingga 20 MB).",
    "photo_h": "1. Foto (kekal pada peranti ini)",
    "photo_label": "Pilih foto haiwan",
    "photo_ready": "Foto dimuatkan pada peranti ini.",
    "pilot_h": "7. Status rintis (pra-daftar; belum ada ukuran di lapangan)",
    "pilot_note": "Metrik lapangan kekal UNMEASURED_PENDING_PILOT sehingga pusat yang bersetuju melengkapkan tempoh asas. Kiraan langkah makmal ialah proksi boleh ulang, bukan masa sukarelawan.",
    "poster_h": "2. Poster",
    "preset_ig_portrait": "Instagram potret 1080 x 1350",
    "preset_ig_story": "Instagram story 1080 x 1920",
    "preset_label": "Saiz",
    "preset_wa_portrait": "WhatsApp potret 1080 x 1350",
    "preset_wa_square": "WhatsApp segi empat 1080 x 1080",
    "privacy": "Tiada apa-apa meninggalkan peranti ini: tiada muat naik, tiada pelayan, tiada penjejakan. Muat turun dicipta dalam pelayar.",
    "raised_label": "Terkumpul setakat ini [simulasi]",
    "repro_bundle": "Himpunan model (awalan SHA-256, bait)",
    "repro_groupcv": "Keputusan ablasi GroupCV v5.4",
    "repro_h": "6. Kad kebolehulangan (nilai yang dipin sahaja)",
    "repro_head4": "AUC kepala menunggu 100+ hari (kelompok)",
    "repro_note": "Dipetik daripada himpunan v5.2.2 dan Writeup yang dibekukan serta laporan GroupCV v5.4. Tiada apa-apa dikira semula dan tiada metrik baharu.",
    "repro_student_batch": "AUC pelajar pada peranti (kelompok)",
    "repro_student_single": "AUC pelajar pada peranti (satu senarai)",
    "repro_teacher": "AUC guru, menunggu lebih sebulan (luar lipatan, lipatan berasingan penyelamat)",
    "reset": "Set semula suntingan foto",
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
    "status_lab": "MEASURED_LAB (proksi makmal)",
    "status_unmeasured": "UNMEASURED_PENDING_PILOT (belum diukur)",
    "sub_adopt": "Temui {name} di {shelter}.",
    "sub_fund": "Terkumpul {raised} daripada {goal} [simulasi]",
    "sub_urgent": "Sila kongsi: haiwan yang lama menunggu perlukan lebih perhatian.",
    "timer_clear": "Kosongkan",
    "timer_h": "4. Pemasa langkah pilihan (peranti ini sahaja)",
    "timer_idle": "Pemasa tidak berjalan.",
    "timer_note": "Pilihan sendiri. Tekan mula apabila anda mula membuat poster dan henti apabila siap. Minit hanya dipaparkan di sini, tidak pernah disimpan atau dihantar, dan hilang apabila halaman dimuat semula. Jika pusat anda menyertai rintis, salin nombor itu ke helaian mingguan dengan tangan.",
    "timer_result": "Poster terakhir mengambil {minutes} minit. Salin dengan tangan; ia tidak disimpan.",
    "timer_running": "Pemasa sedang berjalan.",
    "timer_start": "Mula pemasa",
    "timer_stop": "Henti pemasa",
    "title": "AI Fur Good v5.5 aliran kerja pusat perlindungan luar talian",
    "zoom_label": "Zum"
  },
  "zh": {
    "add_photo": "\u6dfb\u52a0\u7167\u7247",
    "badge_adopt": "\u7b49\u5f85\u9886\u517b",
    "badge_fund": "\u6536\u5bb9\u6240\u52df\u6350 [\u6a21\u62df]",
    "badge_label": "\u5fbd\u7ae0",
    "badge_urgent": "\u7d27\u6025\uff1a\u5df2\u7b49\u5f85\u8d85\u8fc7\u4e00\u4e2a\u6708",
    "banner": "[\u6a21\u62df] \u4e00\u5207\u90fd\u5728\u672c\u8bbe\u5907\u4e0a\u8fd0\u884c\u3002\u7167\u7247\u7edd\u4e0d\u4e0a\u4f20\uff0c\u672c\u9875\u9762\u4e0d\u7ecf\u624b\u4efb\u4f55\u8d44\u91d1\u3002",
    "bright_label": "\u4eae\u5ea6",
    "canvas_label": "\u6d77\u62a5\u9884\u89c8",
    "contrast_label": "\u5bf9\u6bd4\u5ea6",
    "dl_photo": "\u4e0b\u8f7d\u7f16\u8f91\u540e\u7684\u7167\u7247\uff08PNG\uff09",
    "dl_poster": "\u4e0b\u8f7d\u6d77\u62a5\uff08PNG\uff09",
    "footer": "\u8bf7\u76f4\u63a5\u8054\u7cfb {shelter}\u3002\u7531 AI Fur Good \u79bb\u7ebf\u5236\u4f5c\u3002",
    "goal_label": "\u76ee\u6807\u91d1\u989d [\u6a21\u62df]",
    "head_adopt": "\u9886\u517b {name}",
    "head_fund": "\u5e2e\u52a9 {shelter} \u7167\u987e {name}",
    "head_urgent": "{name} \u5df2\u7b49\u5f85\u8d85\u8fc7\u4e00\u4e2a\u6708",
    "lang_label": "\u8bed\u8a00",
    "m10": "M10 \u6536\u5bb9\u6240\u5f52\u56e0\u4e8e\u6d77\u62a5\u7684\u6350\u8d60\uff08\u5b9e\u5730\uff09",
    "m11": "M11 \u6bcd\u8bed\u8005\u5bf9\u6587\u6848\u7684\u8ba4\u53ef\u5ea6\uff08\u5b9e\u5730\uff09",
    "m7": "M7 \u5b9e\u9a8c\u5ba4\u6b65\u9aa4\u6570\uff0c\u4ece\u7167\u7247\u5230\u4e0b\u8f7d\u6d77\u62a5\uff08\u5fc5\u9700\u64cd\u4f5c\uff09",
    "m8": "M8 \u6bcf\u5f20\u6d77\u62a5\u7684\u5fd7\u613f\u8005\u5206\u949f\u6570\uff08\u5b9e\u5730\uff09",
    "m9": "M9 \u4e45\u5f85\u5217\u8868\u7684\u9886\u517b\u5929\u6570\uff08\u5b9e\u5730\uff09",
    "no_photo": "\u5c1a\u65e0\u7167\u7247\uff1a\u4f7f\u7528\u5360\u4f4d\u56fe\u3002",
    "out_h": "3. \u9884\u89c8\u4e0e\u4e0b\u8f7d",
    "panx_label": "\u5de6\u53f3\u79fb\u52a8",
    "pany_label": "\u4e0a\u4e0b\u79fb\u52a8",
    "pet_name_label": "\u5ba0\u7269\u540d\u5b57",
    "photo_bad": "\u8be5\u6587\u4ef6\u4e0d\u662f\u652f\u6301\u7684\u56fe\u7247\uff08PNG\u3001JPEG \u6216 WebP\uff0c\u6700\u5927 20 MB\uff09\u3002",
    "photo_h": "1. \u7167\u7247\uff08\u4ec5\u4fdd\u5b58\u5728\u672c\u8bbe\u5907\uff09",
    "photo_label": "\u9009\u62e9\u4e00\u5f20\u5ba0\u7269\u7167\u7247",
    "photo_ready": "\u7167\u7247\u5df2\u5728\u672c\u8bbe\u5907\u52a0\u8f7d\u3002",
    "pilot_h": "7. \u8bd5\u70b9\u72b6\u6001\uff08\u5df2\u9884\u6ce8\u518c\uff1b\u5c1a\u672a\u8fdb\u884c\u5b9e\u5730\u6d4b\u91cf\uff09",
    "pilot_note": "\u5728\u540c\u610f\u53c2\u4e0e\u7684\u6536\u5bb9\u6240\u5b8c\u6210\u57fa\u7ebf\u671f\u4e4b\u524d\uff0c\u5b9e\u5730\u6307\u6807\u4fdd\u6301 UNMEASURED_PENDING_PILOT\u3002\u5b9e\u9a8c\u5ba4\u6b65\u9aa4\u6570\u662f\u53ef\u590d\u73b0\u7684\u4ee3\u7406\u6307\u6807\uff0c\u4e0d\u662f\u5fd7\u613f\u8005\u7528\u65f6\u3002",
    "poster_h": "2. \u6d77\u62a5",
    "preset_ig_portrait": "Instagram \u7ad6\u7248 1080 x 1350",
    "preset_ig_story": "Instagram \u5feb\u62cd 1080 x 1920",
    "preset_label": "\u5c3a\u5bf8",
    "preset_wa_portrait": "WhatsApp \u7ad6\u7248 1080 x 1350",
    "preset_wa_square": "WhatsApp \u65b9\u5f62 1080 x 1080",
    "privacy": "\u6240\u6709\u5185\u5bb9\u90fd\u4e0d\u4f1a\u79bb\u5f00\u672c\u8bbe\u5907\uff1a\u4e0d\u4e0a\u4f20\u3001\u65e0\u670d\u52a1\u5668\u3001\u65e0\u8ffd\u8e2a\u3002\u4e0b\u8f7d\u6587\u4ef6\u5728\u6d4f\u89c8\u5668\u4e2d\u751f\u6210\u3002",
    "raised_label": "\u5df2\u7b79\u91d1\u989d [\u6a21\u62df]",
    "repro_bundle": "\u6a21\u578b\u5305\uff08SHA-256 \u524d\u7f00\u3001\u5b57\u8282\u6570\uff09",
    "repro_groupcv": "v5.4 GroupCV \u6d88\u878d\u7ed3\u8bba",
    "repro_h": "6. \u53ef\u590d\u73b0\u6027\u5361\u7247\uff08\u4ec5\u5f15\u7528\u5df2\u56fa\u5b9a\u7684\u6570\u503c\uff09",
    "repro_head4": "100 \u5929\u4ee5\u4e0a\u7b49\u5f85\u6a21\u578b\u5934 AUC\uff08\u6279\u91cf\uff09",
    "repro_note": "\u5f15\u81ea\u51bb\u7ed3\u7684 v5.2.2 \u6a21\u578b\u5305\u3001Writeup \u4e0e v5.4 GroupCV \u62a5\u544a\u3002\u6b64\u5904\u4e0d\u91cd\u65b0\u8ba1\u7b97\uff0c\u4e5f\u4e0d\u5f15\u5165\u65b0\u6307\u6807\u3002",
    "repro_student_batch": "\u8bbe\u5907\u7aef\u5b66\u751f\u6a21\u578b AUC\uff08\u6279\u91cf\uff09",
    "repro_student_single": "\u8bbe\u5907\u7aef\u5b66\u751f\u6a21\u578b AUC\uff08\u5355\u6761\u5217\u8868\uff09",
    "repro_teacher": "\u6559\u5e08\u6a21\u578b AUC\uff0c\u7b49\u5f85\u8d85\u8fc7\u4e00\u4e2a\u6708\uff08\u6298\u5916\uff0c\u6309\u6551\u52a9\u8005\u5206\u6298\uff09",
    "reset": "\u91cd\u7f6e\u7167\u7247\u7f16\u8f91",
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
    "status_lab": "MEASURED_LAB\uff08\u5b9e\u9a8c\u5ba4\u4ee3\u7406\u6307\u6807\uff09",
    "status_unmeasured": "UNMEASURED_PENDING_PILOT\uff08\u5c1a\u672a\u6d4b\u91cf\uff09",
    "sub_adopt": "\u5728 {shelter} \u8ba4\u8bc6 {name}\u3002",
    "sub_fund": "\u5df2\u7b79 {raised} / {goal} [\u6a21\u62df]",
    "sub_urgent": "\u8bf7\u8f6c\u53d1\uff1a\u4e45\u5f85\u9886\u517b\u7684\u5ba0\u7269\u9700\u8981\u66f4\u591a\u66dd\u5149\u3002",
    "timer_clear": "\u6e05\u9664",
    "timer_h": "4. \u53ef\u9009\u6b65\u9aa4\u8ba1\u65f6\u5668\uff08\u4ec5\u9650\u672c\u8bbe\u5907\uff09",
    "timer_idle": "\u8ba1\u65f6\u5668\u672a\u8fd0\u884c\u3002",
    "timer_note": "\u81ea\u613f\u4f7f\u7528\u3002\u5f00\u59cb\u5236\u4f5c\u6d77\u62a5\u65f6\u6309\u5f00\u59cb\uff0c\u5b8c\u6210\u540e\u6309\u505c\u6b62\u3002\u5206\u949f\u6570\u53ea\u663e\u793a\u5728\u8fd9\u91cc\uff0c\u4e0d\u4f1a\u4fdd\u5b58\u6216\u53d1\u9001\uff0c\u5237\u65b0\u9875\u9762\u5373\u6d88\u5931\u3002\u5982\u679c\u8d35\u6536\u5bb9\u6240\u53c2\u4e0e\u8bd5\u70b9\uff0c\u8bf7\u624b\u52a8\u628a\u6570\u5b57\u6284\u5230\u6bcf\u5468\u7edf\u8ba1\u8868\u3002",
    "timer_result": "\u4e0a\u4e00\u5f20\u6d77\u62a5\u7528\u65f6 {minutes} \u5206\u949f\u3002\u8bf7\u624b\u52a8\u6284\u5f55\uff0c\u672c\u9875\u4e0d\u4fdd\u5b58\u3002",
    "timer_running": "\u8ba1\u65f6\u4e2d\u3002",
    "timer_start": "\u5f00\u59cb\u8ba1\u65f6",
    "timer_stop": "\u505c\u6b62\u8ba1\u65f6",
    "title": "AI Fur Good v5.5 \u79bb\u7ebf\u6536\u5bb9\u6240\u5de5\u4f5c\u6d41\u7a0b",
    "zoom_label": "\u7f29\u653e"
  }
}/*I18N-END*/;
  var PRESETS = /*PRESETS-BEGIN*/{"ig_portrait": {"h": 1350, "photo": 0.6, "platform": "instagram", "w": 1080}, "ig_story": {"h": 1920, "photo": 0.62, "platform": "instagram", "w": 1080}, "wa_portrait": {"h": 1350, "photo": 0.6, "platform": "whatsapp", "w": 1080}, "wa_square": {"h": 1080, "photo": 0.56, "platform": "whatsapp", "w": 1080}}/*PRESETS-END*/;
  var BADGES = /*BADGES-BEGIN*/{"adopt": {"accent": "#24584a", "bg": "#fdf6e3", "head": "head_adopt", "label": "badge_adopt", "sub": "sub_adopt"}, "fund": {"accent": "#7a3e9d", "bg": "#f4effa", "head": "head_fund", "label": "badge_fund", "sub": "sub_fund"}, "urgent": {"accent": "#b23a1f", "bg": "#fff1ec", "head": "head_urgent", "label": "badge_urgent", "sub": "sub_urgent"}}/*BADGES-END*/;
  var COST = /*COST-BEGIN*/{"avg_donation_usd": 12.0, "donor_points": [0, 1, 5, 25], "hosting_usd": 1.5, "label": "[simulated]", "payment_fee_fixed_usd": 0.3, "payment_fee_rate": 0.029}/*COST-END*/;
  var REPRO = /*REPRO-BEGIN*/[{"key": "repro_bundle", "value": "bf84f90a4bc8 / 249087"}, {"key": "repro_teacher", "value": "0.7072"}, {"key": "repro_student_batch", "value": "0.7038"}, {"key": "repro_student_single", "value": "0.6954"}, {"key": "repro_head4", "value": "0.7748"}, {"key": "repro_groupcv", "value": "KEEP_BASELINE_V522"}]/*REPRO-END*/;
  var METRICS = /*METRICS-BEGIN*/[{"id": "M7", "key": "m7", "kind": "lab", "status": "MEASURED_LAB"}, {"id": "M8", "key": "m8", "kind": "field", "status": "UNMEASURED_PENDING_PILOT"}, {"id": "M9", "key": "m9", "kind": "field", "status": "UNMEASURED_PENDING_PILOT"}, {"id": "M10", "key": "m10", "kind": "field", "status": "UNMEASURED_PENDING_PILOT"}, {"id": "M11", "key": "m11", "kind": "field", "status": "UNMEASURED_PENDING_PILOT"}]/*METRICS-END*/;
  var STEPS = /*STEPS-BEGIN*/[{"control": "photo", "event": "change", "required": true}, {"control": "pet-name", "event": "input", "required": true}, {"control": "shelter", "event": "input", "required": true}, {"control": "preset", "event": "change", "required": false}, {"control": "badge", "event": "change", "required": false}, {"control": "dl-poster", "event": "click", "required": true}]/*STEPS-END*/;
  var LOCALES = ["en", "ms", "zh"];
  var MAX_BYTES = 20 * 1024 * 1024;
  var MAX_SIDE = 6000;
  var TYPES = ["image/png", "image/jpeg", "image/webp"];
  var state = { locale: "en", img: null, t0: null, lastMin: null };

  function $(id) {
    return document.getElementById(id);
  }

  function clampInt(v, lo, hi, dflt) {
    var n = parseInt(v, 10);
    if (!isFinite(n)) {
      return dflt;
    }
    return Math.min(hi, Math.max(lo, n));
  }

  function own(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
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

  function t(key) {
    var d = I18N[state.locale] || I18N.en;
    return Object.prototype.hasOwnProperty.call(d, key) ? d[key] : I18N.en[key];
  }

  function fill(tpl, vars) {
    return tpl.replace(/\{(name|shelter|raised|goal)\}/g, function (m, k) {
      return vars[k];
    });
  }

  function applyLocale(loc) {
    if (LOCALES.indexOf(loc) < 0) {
      return;
    }
    state.locale = loc;
    document.documentElement.lang = loc === "zh" ? "zh-Hans" : loc;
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
    $("timer-status").textContent = timerText();
    renderCards();
    render();
  }

  function edits() {
    return {
      rot: clampInt($("rotate").value, 0, 270, 0) - (clampInt($("rotate").value, 0, 270, 0) % 90),
      zoom: clampInt($("zoom").value, 100, 300, 100) / 100,
      panx: clampInt($("panx").value, -100, 100, 0) / 100,
      pany: clampInt($("pany").value, -100, 100, 0) / 100,
      bright: clampInt($("bright").value, -80, 80, 0),
      contrast: clampInt($("contrast").value, -50, 80, 0)
    };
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

  function retouch(g, x, y, w, h, e) {
    if (e.bright === 0 && e.contrast === 0) {
      return;
    }
    var data = g.getImageData(x, y, w, h);
    var px = data.data;
    var c = (100 + e.contrast) / 100;
    var lut = new Uint8ClampedArray(256);
    for (var v = 0; v < 256; v++) {
      lut[v] = Math.round((v - 128) * c + 128 + e.bright);
    }
    for (var i = 0; i < px.length; i += 4) {
      px[i] = lut[px[i]];
      px[i + 1] = lut[px[i + 1]];
      px[i + 2] = lut[px[i + 2]];
    }
    g.putImageData(data, x, y);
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
    retouch(g, x, y, w, h, e);
  }

  // Break opportunities: after each space-terminated word and around every CJK (or wider) character, so
  // spaced templates holding long unspaced CJK names still wrap; surrogate pairs are never split.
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

  // Split one over-wide token character by character (long unspaced Latin names).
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
    var raised = clampInt($("raised").value, 0, 100000, 0);
    var goal = clampInt($("goal").value, 1, 100000, 1000);
    return {
      name: cleanText($("pet-name").value, 16) || "Mochi",
      shelter: cleanText($("shelter").value, 24) || "Demo Shelter",
      raised: String(raised),
      goal: String(goal),
      ratio: Math.min(1, raised / goal)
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

  // Fit head, sub and (fund) progress bar between the photo and the footer: shrink the type in steps and,
  // only if still too tall at the smallest step, drop trailing sub then head lines.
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

  function textBottom(L, isFund) {
    var after = L.y0 + L.head.length * L.hl + L.sub.length * L.sl;
    return isFund ? after + 36 : after - L.sl + Math.round(L.ss * 0.3);
  }

  function composePoster(canvas) {
    var p = preset();
    var bk = badgeKey();
    var b = BADGES[bk];
    var v = vars();
    var e = edits();
    canvas.width = p.w;
    canvas.height = p.h;
    var g = canvas.getContext("2d");
    g.fillStyle = b.bg;
    g.fillRect(0, 0, p.w, p.h);
    var ph = Math.round(p.h * p.photo);
    drawPhoto(g, 0, 0, p.w, ph, e, b.accent);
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

  function download(canvas, name) {
    canvas.toBlob(function (blob) {
      if (!blob) {
        return;
      }
      var a = document.createElement("a");
      var href = URL.createObjectURL(blob);
      a.href = href;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () {
        URL.revokeObjectURL(href);
      }, 1000);
    }, "image/png");
  }

  function downloadPhoto() {
    var p = preset();
    var ph = Math.round(p.h * p.photo);
    var c = document.createElement("canvas");
    c.width = p.w;
    c.height = ph;
    drawPhoto(c.getContext("2d"), 0, 0, p.w, ph, edits(), "#24584a");
    download(c, "pet-photo-" + p.w + "x" + ph + ".png");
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

  function resetEdits() {
    $("rotate").value = "0";
    $("zoom").value = "100";
    $("panx").value = "0";
    $("pany").value = "0";
    $("bright").value = "0";
    $("contrast").value = "0";
    render();
  }

  // Donor sensitivity [simulated]: integer thousandths of a dollar, so 0 / 1 / 5 / 25 donors give net
  // -1.50 / 9.85 / 55.26 / 282.30 exactly; the verifier mirrors this formula against the frozen cost summary.
  /*SENS-FN-BEGIN*/
  function sensRows(cost) {
    var gift = Math.round(cost.avg_donation_usd * 1000);
    var fee = Math.round(cost.avg_donation_usd * cost.payment_fee_rate * 1000 + cost.payment_fee_fixed_usd * 1000);
    var host = Math.round(cost.hosting_usd * 1000);
    var rows = [];
    for (var i = 0; i < cost.donor_points.length; i++) {
      var n = cost.donor_points[i];
      rows.push({ donors: n, gross: n * gift, fees: n * fee, hosting: host, shelter: n * (gift - fee) - host,
        label: cost.label });
    }
    return rows;
  }

  function money(mills) {
    var neg = mills < 0;
    var c = Math.floor((Math.abs(mills) + 5) / 10);
    var cents = c % 100;
    return (neg ? "-" : "") + Math.floor(c / 100) + "." + (cents < 10 ? "0" : "") + cents;
  }
  /*SENS-FN-END*/

  function cell(tag, text) {
    var el = document.createElement(tag);
    el.textContent = text;
    return el;
  }

  function renderSens() {
    var box = $("sens");
    while (box.firstChild) {
      box.removeChild(box.firstChild);
    }
    var table = document.createElement("table");
    var head = document.createElement("tr");
    var cols = ["sens_col_donors", "sens_col_gross", "sens_col_fees", "sens_col_hosting", "sens_col_net",
      "sens_col_label"];
    for (var i = 0; i < cols.length; i++) {
      var th = cell("th", t(cols[i]));
      th.setAttribute("scope", "col");
      head.appendChild(th);
    }
    table.appendChild(head);
    var rows = sensRows(COST);
    for (var j = 0; j < rows.length; j++) {
      var r = rows[j];
      var tr = document.createElement("tr");
      tr.appendChild(cell("td", String(r.donors)));
      tr.appendChild(cell("td", money(r.gross)));
      tr.appendChild(cell("td", money(r.fees)));
      tr.appendChild(cell("td", money(r.hosting)));
      tr.appendChild(cell("td", money(r.shelter)));
      tr.appendChild(cell("td", r.label));
      table.appendChild(tr);
    }
    box.appendChild(table);
  }

  function renderList(boxId, items, valueOf) {
    var box = $(boxId);
    while (box.firstChild) {
      box.removeChild(box.firstChild);
    }
    for (var i = 0; i < items.length; i++) {
      var row = document.createElement("div");
      row.className = "kv";
      row.appendChild(cell("div", t(items[i].key)));
      row.appendChild(cell("div", valueOf(items[i])));
      box.appendChild(row);
    }
  }

  function requiredSteps() {
    var n = 0;
    for (var i = 0; i < STEPS.length; i++) {
      if (STEPS[i].required === true) {
        n++;
      }
    }
    return n;
  }

  function renderCards() {
    renderSens();
    renderList("repro", REPRO, function (item) {
      return item.value;
    });
    renderList("pilot", METRICS, function (item) {
      if (item.kind === "lab") {
        return t("status_lab") + ": " + requiredSteps() + " / " + STEPS.length;
      }
      return t("status_unmeasured");
    });
  }

  function timerText() {
    if (state.t0 !== null) {
      return t("timer_running");
    }
    if (state.lastMin !== null) {
      return t("timer_result").replace("{minutes}", state.lastMin);
    }
    return t("timer_idle");
  }

  function timerStart() {
    state.t0 = Date.now();
    state.lastMin = null;
    $("timer-status").textContent = timerText();
  }

  function timerStop() {
    if (state.t0 === null) {
      return;
    }
    var ms = Math.max(0, Date.now() - state.t0);
    state.t0 = null;
    state.lastMin = (Math.round(ms / 6000) / 10).toFixed(1);
    $("timer-status").textContent = timerText();
  }

  function timerClear() {
    state.t0 = null;
    state.lastMin = null;
    $("timer-status").textContent = timerText();
  }

  function init() {
    var btns = document.querySelectorAll("button.lang");
    for (var i = 0; i < btns.length; i++) {
      btns[i].addEventListener("click", function (ev) {
        applyLocale(ev.currentTarget.getAttribute("data-locale"));
      });
    }
    $("photo").addEventListener("change", onFile);
    var ids = ["rotate", "zoom", "panx", "pany", "bright", "contrast", "preset", "badge", "pet-name", "shelter",
      "raised", "goal"];
    for (var j = 0; j < ids.length; j++) {
      $(ids[j]).addEventListener("input", render);
      $(ids[j]).addEventListener("change", render);
    }
    $("reset").addEventListener("click", resetEdits);
    $("dl-poster").addEventListener("click", function () {
      var p = $("preset").value;
      download($("canvas"), "poster-" + (own(PRESETS, p) ? p : "wa_portrait") + "-" + state.locale + ".png");
    });
    $("dl-photo").addEventListener("click", downloadPhoto);
    $("timer-start").addEventListener("click", timerStart);
    $("timer-stop").addEventListener("click", timerStop);
    $("timer-clear").addEventListener("click", timerClear);
    applyLocale("en");
  }

  document.addEventListener("DOMContentLoaded", init);
})();
