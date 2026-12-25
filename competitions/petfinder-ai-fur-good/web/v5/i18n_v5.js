// i18n_v5.js — PetFinder.my "AI Fur Good" v5 trilingual string table + v4.1 bridge.
// Pure ES module, zero dependencies, zero network, no eval, no innerHTML.
// Source of truth: Item 341 product spec (i18n.locales, 123 keys x 3 locales = 369 strings).
// Academic competition entry (luohu-arch/petfinder-ai-fur-good). MIT.

export const LOCALES = Object.freeze(["en", "ms", "zh-Hans"]);
export const DEFAULT_LOCALE = "en";
export const STORAGE_KEY = "furgood.locale.v5";
export const EXPECTED_KEY_COUNT = 123;
export const EXPECTED_STRING_COUNT = 369;

export const LOCALE_META = Object.freeze({
  en: Object.freeze({ bcp47: "en-MY", htmlLang: "en", legacyCode: "en", buttonId: "lang-en", buttonLabel: "EN" }),
  ms: Object.freeze({ bcp47: "ms-MY", htmlLang: "ms", legacyCode: "bm", buttonId: "lang-bm", buttonLabel: "BM" }),
  "zh-Hans": Object.freeze({ bcp47: "zh-Hans-MY", htmlLang: "zh-Hans", legacyCode: "en", buttonId: "lang-zh", buttonLabel: "中文" }),
});

// System fonts only (RM0, no web-font download; CSP default-src 'self' blocks remote fonts anyway).
export const FONT_STACK_LATIN = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif';
export const FONT_STACK_CJK =
  '-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "WenQuanYi Micro Hei", sans-serif';

export function fontStackFor(locale) {
  return normalizeLocale(locale) === "zh-Hans" ? FONT_STACK_CJK : FONT_STACK_LATIN;
}

/** Canvas ctx.font string, e.g. canvasFont("zh-Hans", 76, 800). */
export function canvasFont(locale, sizePx, weight = 600) {
  return `${weight} ${Math.round(sizePx)}px ${fontStackFor(locale)}`;
}

/* eslint-disable */
export const STRINGS = Object.freeze({
  "en": Object.freeze({
    "meta.title": "AI Fur Good: Help Shelter Pets Get Adopted Faster",
    "meta.description": "Free, private photo and listing tools for Malaysian animal shelters and rescuers.",
    "lang.label": "Language",
    "lang.en": "English",
    "lang.ms": "Bahasa Melayu",
    "lang.zh": "中文",
    "lang.switched": "Language set to English",
    "nav.skip": "Skip to main content",
    "nav.studio": "Photo Studio",
    "nav.score": "Listing Score",
    "nav.poster": "Poster Studio",
    "nav.campaigns": "Shelter Campaigns",
    "nav.tab_studio": "Listing & Photo Studio",
    "nav.tab_share": "Posters & Campaigns",
    "nav.tab_batch": "Batch Triage & PDF",
    "nav.tab_trust": "Trust, Safety & Cost",
    "nav.how": "How It Works",
    "nav.model": "Model Card",
    "hero.title": "Better photos. Faster adoptions.",
    "hero.subtitle": "Fix a shelter pet's photo in one tap, see what slows its adoption, and share a ready-made poster to Instagram, WhatsApp or TikTok — free, and right on your phone.",
    "hero.cta_start": "Start with a photo",
    "hero.cta_demo": "Try a sample pet",
    "hero.badge_free": "Free for shelters",
    "hero.badge_cost": "RM0 server cost per photo",
    "hero.badge_offline": "Works on a basic phone",
    "privacy.badge": "Photos never leave your phone",
    "privacy.detail": "Editing, scoring and posters all run inside this browser tab. Nothing is uploaded, and location data (GPS) is removed from saved images.",
    "privacy.no_account": "No sign-up. No tracking cookies.",
    "upload.title": "1. Add a photo",
    "upload.drop": "Tap to choose a photo, or drop it here",
    "upload.camera": "Take a photo",
    "upload.hint": "Tip: daylight, eye level, one pet per photo.",
    "upload.error_type": "This file isn't a photo we can open. Try a JPG or PNG.",
    "upload.error_size": "Photo is too large ({mb} MB). Please pick one under {max} MB.",
    "upload.downscaled": "Large photo resized to {w}×{h} so it runs smoothly on your phone.",
    "enhance.title": "2. One-tap enhance",
    "enhance.button": "Enhance photo",
    "enhance.working": "Enhancing…",
    "enhance.done": "Done — brightness, colour and sharpness improved.",
    "enhance.undo": "Undo",
    "enhance.reset": "Reset to original",
    "enhance.strength": "Strength",
    "enhance.warmth": "Warmth",
    "enhance.before": "Before",
    "enhance.after": "After",
    "enhance.slider_label": "Drag to compare before and after",
    "enhance.skipped_flat": "Photo is already well exposed — exposure left unchanged.",
    "enhance.save": "Save enhanced photo",
    "crop.title": "Smart crop",
    "crop.original": "Original",
    "crop.square": "Square 1:1",
    "crop.portrait": "Portrait 4:5",
    "crop.story": "Story 9:16",
    "crop.adjust": "Drag the frame to adjust",
    "crop.auto_note": "Centred on your pet automatically — adjust if needed.",
    "score.title": "3. Adoption-speed check",
    "score.button": "Check listing",
    "score.risk_label": "Risk of slow adoption",
    "score.band_low": "Low",
    "score.band_med": "Medium",
    "score.band_high": "High",
    "score.photo_quality": "Photo quality {q}/100",
    "score.change": "After enhance: {before} → {after}",
    "score.honesty": "An estimate from a model trained on past PetFinder.my listings — a guide, not a promise.",
    "tips.title": "What to fix first",
    "tips.more_photos": "Add {n} more photos — listings with 3+ photos tend to be adopted sooner.",
    "tips.brighter": "Retake in daylight or tap Enhance — the photo is too dark.",
    "tips.blur": "The photo is blurry — hold the phone steady or tap on the pet's eyes to focus.",
    "tips.description": "Write 2–3 sentences about personality, e.g. \"loves belly rubs, good with kids\".",
    "tips.vaccinated": "Mention vaccination and deworming status — adopters look for it.",
    "tips.sterilized": "Say whether the pet is spayed/neutered.",
    "tips.fee": "Consider a lower or waived adoption fee for seniors.",
    "tips.apply": "Apply",
    "tips.impact": "Estimated effect: {d} pts",
    "poster.title": "4. Share a poster",
    "poster.type_adopt": "Adoption poster",
    "poster.type_sponsor": "Sponsor card",
    "poster.format": "Format",
    "poster.fmt_ig_square": "Instagram post 1:1",
    "poster.fmt_ig_portrait": "Instagram post 4:5",
    "poster.fmt_wa_status": "WhatsApp Status",
    "poster.fmt_wa_card": "WhatsApp chat card",
    "poster.fmt_tiktok": "TikTok photo",
    "poster.headline_adopt": "Adopt {name}",
    "poster.headline_adopt_short": "Adopt me!",
    "poster.headline_sponsor": "Help {name} get {goal}",
    "poster.facts": "{age} · {sex} · {status}",
    "poster.age_months": "{n} months",
    "poster.age_years": "{n} years",
    "poster.sex_m": "Male",
    "poster.sex_f": "Female",
    "poster.status_vax": "Vaccinated",
    "poster.status_neutered": "Spayed/neutered",
    "poster.cta_adopt": "Message the shelter to meet {name}",
    "poster.cta_sponsor": "RM{amount} covers {item}",
    "poster.qr_placeholder": "Shelter QR / link here",
    "poster.demo_watermark": "DEMO",
    "poster.export": "Download image",
    "poster.share": "Share",
    "poster.share_fallback": "Saved to your device. Open {app} and choose this image.",
    "poster.safe_zone_toggle": "Show app safe zones",
    "poster.text_too_long": "Name shortened to fit the poster.",
    "campaign.title": "Shelter campaign hub",
    "campaign.disclaimer": "Demo / Pilot Schema — Real Shelter Integration Ready. All campaigns, amounts and receipts shown are synthetic examples. No money is collected on this site.",
    "campaign.tier_medical": "Medical care",
    "campaign.tier_spay_neuter": "Spay / neuter",
    "campaign.tier_food": "Food",
    "campaign.tier_foster": "Foster care",
    "campaign.raised": "{raised} of {goal} pledged (simulated)",
    "campaign.breakdown": "Where the money goes",
    "campaign.receipts": "Receipts",
    "campaign.receipt_placeholder": "Receipt placeholder — a real shelter uploads its vet invoice here.",
    "campaign.badge_demo": "Demo data",
    "campaign.badge_unverified": "Not yet verified",
    "campaign.badge_verified": "Verified shelter",
    "campaign.pledge_cta": "Sponsor RM{amount}",
    "campaign.pledge_demo_note": "Demo only: this records a simulated pledge in your browser. Real donations go through the shelter's own official channel.",
    "campaign.ends": "Ends {date}",
    "campaign.estimate_note": "Costs are illustrative Malaysian estimates, not vet quotes.",
    "footer.privacy": "Privacy: no photos, names or listings are sent to any server. Language choice is stored only on this device.",
    "footer.license": "Code: MIT · Docs: CC BY 4.0 · Academic competition entry",
    "footer.no_scrape": "No live data is scraped from petfinder.my.",
    "footer.demo": "Fundraising features are a demo — no payments are processed."
  }),
  "ms": Object.freeze({
    "meta.title": "AI Fur Good: Bantu Haiwan Rumah Perlindungan Diambil Angkat Lebih Cepat",
    "meta.description": "Alat foto dan iklan percuma serta peribadi untuk rumah perlindungan dan penyelamat haiwan di Malaysia.",
    "lang.label": "Bahasa",
    "lang.en": "English",
    "lang.ms": "Bahasa Melayu",
    "lang.zh": "中文",
    "lang.switched": "Bahasa ditukar ke Bahasa Melayu",
    "nav.skip": "Langkau ke kandungan utama",
    "nav.studio": "Studio Foto",
    "nav.score": "Skor Iklan",
    "nav.poster": "Studio Poster",
    "nav.campaigns": "Kempen Rumah Perlindungan",
    "nav.tab_studio": "Iklan & Studio Foto",
    "nav.tab_share": "Poster & Kempen",
    "nav.tab_batch": "Saringan Pukal & PDF",
    "nav.tab_trust": "Kepercayaan, Keselamatan & Kos",
    "nav.how": "Cara Ia Berfungsi",
    "nav.model": "Kad Model",
    "hero.title": "Foto lebih cantik. Diambil angkat lebih cepat.",
    "hero.subtitle": "Baiki foto haiwan rumah perlindungan dengan satu sentuhan, lihat apa yang melambatkan pengambilan angkatnya, dan kongsi poster siap ke Instagram, WhatsApp atau TikTok — percuma, terus dari telefon anda.",
    "hero.cta_start": "Mula dengan foto",
    "hero.cta_demo": "Cuba contoh haiwan",
    "hero.badge_free": "Percuma untuk rumah perlindungan",
    "hero.badge_cost": "Kos pelayan RM0 bagi setiap foto",
    "hero.badge_offline": "Berfungsi pada telefon biasa",
    "privacy.badge": "Foto tidak pernah keluar dari telefon anda",
    "privacy.detail": "Suntingan, skor dan poster semuanya diproses dalam tab pelayar ini. Tiada apa-apa dimuat naik, dan data lokasi (GPS) dibuang daripada imej yang disimpan.",
    "privacy.no_account": "Tiada pendaftaran. Tiada kuki penjejakan.",
    "upload.title": "1. Tambah foto",
    "upload.drop": "Sentuh untuk pilih foto, atau lepaskan di sini",
    "upload.camera": "Ambil gambar",
    "upload.hint": "Petua: cahaya siang, paras mata, seekor haiwan setiap foto.",
    "upload.error_type": "Fail ini bukan foto yang boleh dibuka. Cuba JPG atau PNG.",
    "upload.error_size": "Foto terlalu besar ({mb} MB). Sila pilih foto bawah {max} MB.",
    "upload.downscaled": "Foto besar dikecilkan ke {w}×{h} supaya lancar di telefon anda.",
    "enhance.title": "2. Baiki dengan satu sentuhan",
    "enhance.button": "Baiki foto",
    "enhance.working": "Sedang dibaiki…",
    "enhance.done": "Siap — kecerahan, warna dan ketajaman ditambah baik.",
    "enhance.undo": "Buat asal",
    "enhance.reset": "Kembali ke asal",
    "enhance.strength": "Kekuatan",
    "enhance.warmth": "Kehangatan warna",
    "enhance.before": "Sebelum",
    "enhance.after": "Selepas",
    "enhance.slider_label": "Seret untuk banding sebelum dan selepas",
    "enhance.skipped_flat": "Foto sudah cukup terang — pendedahan tidak diubah.",
    "enhance.save": "Simpan foto yang dibaiki",
    "crop.title": "Pangkas pintar",
    "crop.original": "Asal",
    "crop.square": "Segi empat 1:1",
    "crop.portrait": "Potret 4:5",
    "crop.story": "Story 9:16",
    "crop.adjust": "Seret bingkai untuk laraskan",
    "crop.auto_note": "Dipusatkan pada haiwan anda secara automatik — laraskan jika perlu.",
    "score.title": "3. Semakan kelajuan pengambilan angkat",
    "score.button": "Semak iklan",
    "score.risk_label": "Risiko lambat diambil angkat",
    "score.band_low": "Rendah",
    "score.band_med": "Sederhana",
    "score.band_high": "Tinggi",
    "score.photo_quality": "Kualiti foto {q}/100",
    "score.change": "Selepas dibaiki: {before} → {after}",
    "score.honesty": "Anggaran daripada model yang dilatih dengan iklan PetFinder.my lepas — panduan, bukan janji.",
    "tips.title": "Apa yang perlu dibaiki dahulu",
    "tips.more_photos": "Tambah {n} lagi foto — iklan dengan 3 foto atau lebih biasanya lebih cepat diambil angkat.",
    "tips.brighter": "Ambil semula di bawah cahaya siang atau tekan Baiki — foto terlalu gelap.",
    "tips.blur": "Foto kabur — pegang telefon dengan stabil atau sentuh mata haiwan untuk fokus.",
    "tips.description": "Tulis 2–3 ayat tentang perangai, contohnya \"suka diusap perut, mesra kanak-kanak\".",
    "tips.vaccinated": "Nyatakan status vaksinasi dan rawatan cacing — bakal pemilik mencarinya.",
    "tips.sterilized": "Nyatakan sama ada haiwan sudah dimandulkan.",
    "tips.fee": "Pertimbangkan yuran pengambilan angkat lebih rendah atau percuma untuk haiwan berusia.",
    "tips.apply": "Guna",
    "tips.impact": "Kesan anggaran: {d} mata",
    "poster.title": "4. Kongsi poster",
    "poster.type_adopt": "Poster ambil angkat",
    "poster.type_sponsor": "Kad tajaan",
    "poster.format": "Format",
    "poster.fmt_ig_square": "Hantaran Instagram 1:1",
    "poster.fmt_ig_portrait": "Hantaran Instagram 4:5",
    "poster.fmt_wa_status": "Status WhatsApp",
    "poster.fmt_wa_card": "Kad sembang WhatsApp",
    "poster.fmt_tiktok": "Foto TikTok",
    "poster.headline_adopt": "Ambil {name} sebagai ahli keluarga",
    "poster.headline_adopt_short": "Ambil saya!",
    "poster.headline_sponsor": "Bantu {name} mendapat {goal}",
    "poster.facts": "{age} · {sex} · {status}",
    "poster.age_months": "{n} bulan",
    "poster.age_years": "{n} tahun",
    "poster.sex_m": "Jantan",
    "poster.sex_f": "Betina",
    "poster.status_vax": "Sudah divaksin",
    "poster.status_neutered": "Sudah dimandulkan",
    "poster.cta_adopt": "Hubungi rumah perlindungan untuk berjumpa {name}",
    "poster.cta_sponsor": "RM{amount} menampung {item}",
    "poster.qr_placeholder": "QR / pautan rumah perlindungan di sini",
    "poster.demo_watermark": "DEMO",
    "poster.export": "Muat turun imej",
    "poster.share": "Kongsi",
    "poster.share_fallback": "Disimpan dalam peranti anda. Buka {app} dan pilih imej ini.",
    "poster.safe_zone_toggle": "Tunjuk zon selamat aplikasi",
    "poster.text_too_long": "Nama dipendekkan supaya muat dalam poster.",
    "campaign.title": "Hab kempen rumah perlindungan",
    "campaign.disclaimer": "Skema Demo / Perintis — Sedia untuk Integrasi Rumah Perlindungan Sebenar. Semua kempen, jumlah dan resit yang dipaparkan ialah contoh sintetik. Tiada wang dikutip di laman ini.",
    "campaign.tier_medical": "Rawatan perubatan",
    "campaign.tier_spay_neuter": "Pemandulan",
    "campaign.tier_food": "Makanan",
    "campaign.tier_foster": "Jagaan sementara (foster)",
    "campaign.raised": "{raised} daripada {goal} diikrarkan (simulasi)",
    "campaign.breakdown": "Ke mana wang digunakan",
    "campaign.receipts": "Resit",
    "campaign.receipt_placeholder": "Ruang resit — rumah perlindungan sebenar memuat naik invois veterinar di sini.",
    "campaign.badge_demo": "Data demo",
    "campaign.badge_unverified": "Belum disahkan",
    "campaign.badge_verified": "Rumah perlindungan disahkan",
    "campaign.pledge_cta": "Taja RM{amount}",
    "campaign.pledge_demo_note": "Demo sahaja: ini merekod ikrar simulasi dalam pelayar anda. Derma sebenar melalui saluran rasmi rumah perlindungan.",
    "campaign.ends": "Tamat {date}",
    "campaign.estimate_note": "Kos ialah anggaran ilustrasi di Malaysia, bukan sebut harga veterinar.",
    "footer.privacy": "Privasi: tiada foto, nama atau iklan dihantar ke mana-mana pelayan. Pilihan bahasa disimpan pada peranti ini sahaja.",
    "footer.license": "Kod: MIT · Dokumen: CC BY 4.0 · Penyertaan pertandingan akademik",
    "footer.no_scrape": "Tiada data langsung dikikis dari petfinder.my.",
    "footer.demo": "Ciri kutipan dana ialah demo — tiada pembayaran diproses."
  }),
  "zh-Hans": Object.freeze({
    "meta.title": "AI Fur Good：助收容所毛孩更快被领养",
    "meta.description": "为马来西亚动物收容所和救援者打造的免费、私密的照片与刊登工具。",
    "lang.label": "语言",
    "lang.en": "English",
    "lang.ms": "Bahasa Melayu",
    "lang.zh": "中文",
    "lang.switched": "已切换为中文",
    "nav.skip": "跳到主要内容",
    "nav.studio": "照片工作室",
    "nav.score": "刊登评分",
    "nav.poster": "海报工作室",
    "nav.campaigns": "收容所募捐活动",
    "nav.tab_studio": "刊登与照片工作室",
    "nav.tab_share": "海报与募捐",
    "nav.tab_batch": "批量筛查与 PDF",
    "nav.tab_trust": "信任、安全与成本",
    "nav.how": "运作原理",
    "nav.model": "模型说明卡",
    "hero.title": "照片更好看，领养更快速。",
    "hero.subtitle": "一键修好收容所毛孩的照片，看清拖慢领养的原因，并把现成海报分享到 Instagram、WhatsApp 或 TikTok——免费，全程在你的手机上完成。",
    "hero.cta_start": "从一张照片开始",
    "hero.cta_demo": "试用示例毛孩",
    "hero.badge_free": "收容所免费使用",
    "hero.badge_cost": "每张照片服务器成本 RM0",
    "hero.badge_offline": "普通手机也能用",
    "privacy.badge": "照片永远不会离开你的手机",
    "privacy.detail": "编辑、评分和海报全部在此浏览器分页内完成。不会上传任何内容，保存的图片也会去除位置信息（GPS）。",
    "privacy.no_account": "无需注册，无追踪 Cookie。",
    "upload.title": "1. 添加照片",
    "upload.drop": "点击选择照片，或拖放到这里",
    "upload.camera": "拍照",
    "upload.hint": "小贴士：自然光、与毛孩视线齐平、每张只拍一只。",
    "upload.error_type": "无法打开这个文件，请改用 JPG 或 PNG 照片。",
    "upload.error_size": "照片过大（{mb} MB），请选择小于 {max} MB 的照片。",
    "upload.downscaled": "大照片已缩小至 {w}×{h}，以便在手机上流畅运行。",
    "enhance.title": "2. 一键优化",
    "enhance.button": "优化照片",
    "enhance.working": "优化中…",
    "enhance.done": "完成——亮度、色彩和清晰度已改善。",
    "enhance.undo": "撤销",
    "enhance.reset": "恢复原图",
    "enhance.strength": "强度",
    "enhance.warmth": "暖色调",
    "enhance.before": "优化前",
    "enhance.after": "优化后",
    "enhance.slider_label": "拖动以对比优化前后",
    "enhance.skipped_flat": "照片曝光已很好——未调整曝光。",
    "enhance.save": "保存优化后的照片",
    "crop.title": "智能裁剪",
    "crop.original": "原始比例",
    "crop.square": "方形 1:1",
    "crop.portrait": "竖版 4:5",
    "crop.story": "限时动态 9:16",
    "crop.adjust": "拖动框架以调整",
    "crop.auto_note": "已自动以毛孩为中心——如有需要可手动调整。",
    "score.title": "3. 领养速度检测",
    "score.button": "检测刊登",
    "score.risk_label": "领养缓慢风险",
    "score.band_low": "低",
    "score.band_med": "中",
    "score.band_high": "高",
    "score.photo_quality": "照片质量 {q}/100",
    "score.change": "优化后：{before} → {after}",
    "score.honesty": "这是基于以往 PetFinder.my 刊登数据训练的模型估算——仅供参考，并非保证。",
    "tips.title": "优先改进事项",
    "tips.more_photos": "再加 {n} 张照片——有 3 张以上照片的刊登通常更快被领养。",
    "tips.brighter": "照片太暗，请在自然光下重拍或点击「优化」。",
    "tips.blur": "照片模糊——请稳住手机，或点按毛孩的眼睛对焦。",
    "tips.description": "写 2–3 句性格描述，例如「喜欢被摸肚子，和小孩相处融洽」。",
    "tips.vaccinated": "注明疫苗与驱虫情况——领养人很关注这一点。",
    "tips.sterilized": "注明是否已绝育。",
    "tips.fee": "老年毛孩可考虑降低或免除领养费。",
    "tips.apply": "应用",
    "tips.impact": "预计影响：{d} 分",
    "poster.title": "4. 分享海报",
    "poster.type_adopt": "领养海报",
    "poster.type_sponsor": "赞助卡",
    "poster.format": "尺寸",
    "poster.fmt_ig_square": "Instagram 帖子 1:1",
    "poster.fmt_ig_portrait": "Instagram 帖子 4:5",
    "poster.fmt_wa_status": "WhatsApp 动态",
    "poster.fmt_wa_card": "WhatsApp 聊天卡片",
    "poster.fmt_tiktok": "TikTok 图文",
    "poster.headline_adopt": "领养 {name}",
    "poster.headline_adopt_short": "带我回家吧！",
    "poster.headline_sponsor": "帮 {name} 完成{goal}",
    "poster.facts": "{age} · {sex} · {status}",
    "poster.age_months": "{n} 个月",
    "poster.age_years": "{n} 岁",
    "poster.sex_m": "公",
    "poster.sex_f": "母",
    "poster.status_vax": "已打疫苗",
    "poster.status_neutered": "已绝育",
    "poster.cta_adopt": "联系收容所，来见见 {name}",
    "poster.cta_sponsor": "RM{amount} 可支付{item}",
    "poster.qr_placeholder": "此处放收容所二维码/链接",
    "poster.demo_watermark": "演示",
    "poster.export": "下载图片",
    "poster.share": "分享",
    "poster.share_fallback": "已保存到设备。请打开 {app} 并选择这张图片。",
    "poster.safe_zone_toggle": "显示平台安全区",
    "poster.text_too_long": "名字过长，已缩短以适配海报。",
    "campaign.title": "收容所募捐中心",
    "campaign.disclaimer": "演示／试点架构——可直接对接真实收容所。此处显示的所有活动、金额和收据均为合成示例，本网站不收取任何款项。",
    "campaign.tier_medical": "医疗护理",
    "campaign.tier_spay_neuter": "绝育",
    "campaign.tier_food": "粮食",
    "campaign.tier_foster": "寄养",
    "campaign.raised": "已认捐 {raised} / {goal}（模拟）",
    "campaign.breakdown": "资金用途",
    "campaign.receipts": "收据",
    "campaign.receipt_placeholder": "收据占位——真实收容所会在此上传兽医账单。",
    "campaign.badge_demo": "演示数据",
    "campaign.badge_unverified": "尚未认证",
    "campaign.badge_verified": "已认证收容所",
    "campaign.pledge_cta": "赞助 RM{amount}",
    "campaign.pledge_demo_note": "仅为演示：此操作只在你的浏览器中记录一笔模拟认捐。真实捐款请通过收容所的官方渠道。",
    "campaign.ends": "{date} 截止",
    "campaign.estimate_note": "费用为马来西亚示意性估算，并非兽医报价。",
    "footer.privacy": "隐私：不会向任何服务器发送照片、名字或刊登信息。语言选择仅保存在本设备上。",
    "footer.license": "代码：MIT · 文档：CC BY 4.0 · 学术竞赛作品",
    "footer.no_scrape": "未从 petfinder.my 抓取任何实时数据。",
    "footer.demo": "募捐功能仅为演示——不处理任何付款。"
  })
});
/* eslint-enable */

/** Map loose codes (bm, ms-MY, zh, zh-CN, zh-Hans-MY, EN) to one of LOCALES; null if unknown. */
export function normalizeLocale(code) {
  if (typeof code !== "string") return null;
  const c = code.trim().toLowerCase();
  if (!c) return null;
  if (c === "en" || c.startsWith("en-")) return "en";
  if (c === "ms" || c === "bm" || c.startsWith("ms-") || c === "my") return "ms";
  if (c === "zh" || c.startsWith("zh-") || c === "zh_hans" || c === "cn") return "zh-Hans";
  return null;
}

const PLACEHOLDER_RE = /\{([A-Za-z_][A-Za-z0-9_]*)\}/g;

/** Sorted unique {placeholder} names in a template string. */
export function placeholdersOf(template) {
  const out = new Set();
  String(template).replace(PLACEHOLDER_RE, (_, k) => {
    out.add(k);
    return "";
  });
  return [...out].sort();
}

/** {name} interpolation identical to shelter_v4.js fmt(); unknown placeholders render as "". */
export function interpolate(template, vars) {
  return String(template).replace(PLACEHOLDER_RE, (_, k) =>
    vars && Object.prototype.hasOwnProperty.call(vars, k) && vars[k] !== undefined && vars[k] !== null ? String(vars[k]) : ""
  );
}

const warned = new Set();
/** L2: active locale -> en -> the key itself. Warns once per missing key (dev only, silent in tests if onMissing given). */
export function translate(locale, key, vars, onMissing) {
  const loc = normalizeLocale(locale) || DEFAULT_LOCALE;
  const table = STRINGS[loc];
  let tpl = table && Object.prototype.hasOwnProperty.call(table, key) ? table[key] : undefined;
  if (tpl === undefined || tpl === "") {
    tpl = Object.prototype.hasOwnProperty.call(STRINGS.en, key) ? STRINGS.en[key] : undefined;
    if (!warned.has(key)) {
      warned.add(key);
      if (typeof onMissing === "function") onMissing(key, loc);
    }
  }
  if (tpl === undefined) return String(key);
  return interpolate(tpl, vars);
}

/* ------------------------------ persistence ------------------------------ */

/** In-memory Storage-like fallback (Node, Safari private mode, storage disabled). */
export function createMemoryStorage() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => void m.set(k, String(v)),
    removeItem: (k) => void m.delete(k),
  };
}

/** Return globalThis.localStorage if usable, else null — never throws (SecurityError in sandboxed iframes). */
export function getBrowserStorage(root = globalThis) {
  try {
    const s = root && root.localStorage;
    if (!s) return null;
    const probe = "__furgood_probe__";
    s.setItem(probe, "1");
    s.removeItem(probe);
    return s;
  } catch (_) {
    return null;
  }
}

export function readStoredLocale(storage) {
  try {
    return storage ? normalizeLocale(storage.getItem(STORAGE_KEY)) : null;
  } catch (_) {
    return null;
  }
}

export function writeStoredLocale(storage, locale) {
  const loc = normalizeLocale(locale);
  if (!loc || !storage) return false;
  try {
    storage.setItem(STORAGE_KEY, loc); // only the 2-7 char locale code is ever stored
    return true;
  } catch (_) {
    return false; // quota / private mode: in-memory only, no error toast
  }
}

/** read_order: ?lang= -> localStorage -> navigator.languages -> en. */
export function resolveInitialLocale({ search = "", storage = null, languages = [] } = {}) {
  let q = null;
  try {
    const m = /[?&]lang=([^&#]*)/.exec(String(search || ""));
    q = m ? normalizeLocale(decodeURIComponent(m[1])) : null;
  } catch (_) {
    q = null;
  }
  if (q) return { locale: q, source: "query" };
  const s = readStoredLocale(storage);
  if (s) return { locale: s, source: "storage" };
  for (const l of Array.isArray(languages) ? languages : []) {
    const n = normalizeLocale(l);
    if (n) return { locale: n, source: "navigator" };
  }
  return { locale: DEFAULT_LOCALE, source: "default" };
}

/* ------------------------------ v4.1 bridge ------------------------------ */

/**
 * Drop-in bridge onto the live v4.1 page (judge_v41.js + shelter_v4.js), which only knows
 * setLanguage("en"|"bm") wired to buttons #lang-en / #lang-bm.
 *   setLocale("ms")      -> legacy setLanguage("bm")
 *   setLocale("en")      -> legacy setLanguage("en")
 *   setLocale("zh-Hans") -> legacy setLanguage("en") then overlay zh strings on v5-owned nodes only
 * Never touches the v4.1 listeners; never uses innerHTML (textContent / setAttribute only).
 */
export function createI18n({ root = globalThis, storage, search, languages, onMissing, legacyTargets } = {}) {
  const store = storage === undefined ? getBrowserStorage(root) || createMemoryStorage() : storage || createMemoryStorage();
  const loc0 = resolveInitialLocale({
    search: search !== undefined ? search : root && root.location ? root.location.search : "",
    storage: store,
    languages: languages !== undefined ? languages : root && root.navigator ? root.navigator.languages || [] : [],
  });
  let locale = loc0.locale;
  const legacyCalls = [];
  const listeners = new Set();

  function legacyApis() {
    if (Array.isArray(legacyTargets)) return legacyTargets;
    const out = [];
    for (const name of ["FurGoodV4", "FurGoodV41"]) {
      const api = root && root[name];
      if (api && typeof api.setLanguage === "function") out.push(api);
    }
    return out;
  }

  function t(key, vars) {
    return translate(locale, key, vars, onMissing);
  }

  function applyDom(doc) {
    if (!doc || typeof doc.querySelectorAll !== "function") return 0;
    let n = 0;
    if (doc.documentElement) {
      doc.documentElement.lang = LOCALE_META[locale].htmlLang;
      if (doc.documentElement.setAttribute) doc.documentElement.setAttribute("dir", "ltr");
    }
    for (const el of doc.querySelectorAll("[data-i18n]")) {
      el.textContent = t(el.getAttribute("data-i18n"));
      n++;
    }
    for (const el of doc.querySelectorAll("[data-i18n-attr]")) {
      for (const pair of String(el.getAttribute("data-i18n-attr")).split(";")) {
        const i = pair.indexOf(":");
        if (i <= 0) continue;
        const attr = pair.slice(0, i).trim();
        if (/^on/i.test(attr) || attr === "style" || attr === "src" || attr === "href") continue; // XSS posture
        el.setAttribute(attr, t(pair.slice(i + 1).trim()));
        n++;
      }
    }
    for (const code of LOCALES) {
      const btn = doc.getElementById ? doc.getElementById(LOCALE_META[code].buttonId) : null;
      if (btn) {
        if (btn.classList) btn.classList.toggle("lang-active", code === locale);
        if (btn.setAttribute) btn.setAttribute("aria-pressed", code === locale ? "true" : "false");
      }
    }
    const status = doc.getElementById ? doc.getElementById("lang-status") : null;
    if (status) status.textContent = t("lang.switched");
    return n;
  }

  function setLocale(code, { persist = true } = {}) {
    const next = normalizeLocale(code);
    if (!next) return locale;
    locale = next;
    const legacy = LOCALE_META[next].legacyCode;
    for (const api of legacyApis()) {
      try {
        api.setLanguage(legacy);
        legacyCalls.push(legacy);
      } catch (_) {
        /* a broken legacy module must never break locale switching */
      }
    }
    if (persist) writeStoredLocale(store, next);
    applyDom(root && root.document);
    for (const fn of listeners) {
      try {
        fn(next);
      } catch (_) {}
    }
    return locale;
  }

  /** Override window.FurGoodI18n.t(key, fallback) (app.js:424): v5 key wins, else v4.1 behaviour. */
  function wrapLegacyI18n(prev) {
    return {
      t(key, fallback) {
        if (Object.prototype.hasOwnProperty.call(STRINGS.en, key)) return t(key);
        if (prev && typeof prev.t === "function") return prev.t(key, fallback);
        return fallback;
      },
    };
  }

  function install() {
    if (!root) return null;
    const prev = root.FurGoodI18n;
    root.FurGoodI18n = wrapLegacyI18n(prev);
    const api = { LOCALES, t, getLocale: () => locale, setLocale, onChange };
    root.FurGoodI18nV5 = api;
    const doc = root.document;
    if (doc && doc.getElementById) {
      const zh = doc.getElementById("lang-zh");
      if (zh && zh.addEventListener) zh.addEventListener("click", () => setLocale("zh-Hans"));
      // lang-en / lang-bm keep their v4.1 listeners; we only add ours alongside.
      const en = doc.getElementById("lang-en");
      if (en && en.addEventListener) en.addEventListener("click", () => setLocale("en"));
      const bm = doc.getElementById("lang-bm");
      if (bm && bm.addEventListener) bm.addEventListener("click", () => setLocale("ms"));
    }
    setLocale(locale, { persist: loc0.source === "query" });
    return api;
  }

  function onChange(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  }

  return {
    t,
    getLocale: () => locale,
    getInitialSource: () => loc0.source,
    setLocale,
    applyDom,
    install,
    onChange,
    wrapLegacyI18n,
    legacyCalls,
    storage: store,
  };
}

/* ------------------------------ L13 audit ------------------------------ */

/** Keys whose ms / zh-Hans value is intentionally identical to EN (language self-names, pure placeholders, loanwords). */
export const L13_IDENTICAL_ALLOWLIST = Object.freeze({
  ms: Object.freeze(["lang.en", "lang.ms", "lang.zh", "poster.facts", "poster.format", "crop.story", "poster.demo_watermark"]),
  "zh-Hans": Object.freeze(["lang.en", "lang.ms", "lang.zh", "poster.facts"]),
});

/** Latin tokens allowed inside zh-Hans strings: brand / platform names, units, acronyms, code identifiers. */
export const L13_LATIN_TOKEN_ALLOWLIST = Object.freeze([
  "AI", "Fur", "Good", "PetFinder.my", "petfinder.my", "Instagram", "WhatsApp", "TikTok",
  "RM", "PDF", "GPS", "JPG", "PNG", "MB", "QR", "Cookie", "MIT", "CC", "BY", "AUC",
  "English", "Bahasa", "Melayu",
]);

/** English function words that must never appear in ms strings (loanwords like foto/poster/status are Malay). */
export const L13_ENGLISH_STOPWORDS = Object.freeze([
  "the", "and", "your", "you", "with", "of", "to", "for", "this", "here", "is", "are", "be", "on", "in", "it",
  "from", "not", "no", "or", "an", "a", "get", "set", "help", "adopt", "photo", "shelter", "share", "download",
]);

/** Extra Latin words allowed in ms strings (brand names, acronyms, established Malaysian loanwords per glossary). */
export const L13_MS_LATIN_ALLOWLIST = Object.freeze(["foster", "Story", "DEMO", "TikTok", "WhatsApp", "Instagram"]);

/**
 * L13 zero-English-leakage audit over the v5 string table.
 * Returns { ok, checked, hits:[{locale,key,reason,token?}] }.
 */
export function checkZeroEnglishLeakage(table = STRINGS) {
  const hits = [];
  let checked = 0;
  const stop = new Set(L13_ENGLISH_STOPWORDS.map((w) => w.toLowerCase()));
  const zhAllowed = new Set(L13_LATIN_TOKEN_ALLOWLIST);
  for (const loc of ["ms", "zh-Hans"]) {
    const tab = table[loc] || {};
    for (const key of Object.keys(table.en)) {
      checked++;
      const v = tab[key];
      if (typeof v !== "string" || v === "") {
        hits.push({ locale: loc, key, reason: "missing" });
        continue;
      }
      if (v === table.en[key] && !L13_IDENTICAL_ALLOWLIST[loc].includes(key)) {
        hits.push({ locale: loc, key, reason: "identical_to_en" });
      }
      if (L13_IDENTICAL_ALLOWLIST[loc].includes(key)) continue;
      const stripped = v.replace(PLACEHOLDER_RE, " ");
      const tokens = stripped.match(/[A-Za-z][A-Za-z.]*[A-Za-z]|[A-Za-z]/g) || [];
      if (loc === "zh-Hans") {
        for (const tok of tokens) {
          if (!zhAllowed.has(tok) && !zhAllowed.has(tok.replace(/\.$/, ""))) hits.push({ locale: loc, key, reason: "latin_token", token: tok });
        }
      } else {
        for (const tok of tokens) {
          if (L13_MS_LATIN_ALLOWLIST.includes(tok) || zhAllowed.has(tok)) continue;
          if (stop.has(tok.toLowerCase())) hits.push({ locale: loc, key, reason: "english_word", token: tok });
        }
      }
    }
  }
  return { ok: hits.length === 0, checked, hits };
}

/** L1 parity: same key set, no empty strings, identical placeholder sets. */
export function checkParity(table = STRINGS) {
  const problems = [];
  const keys = Object.keys(table.en);
  for (const loc of LOCALES) {
    const tab = table[loc] || {};
    const k2 = Object.keys(tab);
    if (k2.length !== keys.length) problems.push({ locale: loc, reason: "key_count", got: k2.length });
    for (const k of keys) {
      if (typeof tab[k] !== "string" || tab[k] === "") problems.push({ locale: loc, key: k, reason: "missing_or_empty" });
      else if (placeholdersOf(tab[k]).join(",") !== placeholdersOf(table.en[k]).join(","))
        problems.push({ locale: loc, key: k, reason: "placeholder_mismatch" });
    }
    for (const k of k2) if (!Object.prototype.hasOwnProperty.call(table.en, k)) problems.push({ locale: loc, key: k, reason: "extra_key" });
  }
  return { ok: problems.length === 0, keys: keys.length, strings: keys.length * LOCALES.length, problems };
}

/** L10 helper: RM formatting with no decimals in every locale (never ¥ / 元 / $). */
export function formatRmFromSen(sen) {
  if (!Number.isSafeInteger(sen) || sen < 0) throw new RangeError("sen must be a non-negative safe integer");
  const r = sen % 100;
  const whole = (sen - r) / 100 + (r >= 50 ? 1 : 0); // integer-only rounding, no float RM
  return "RM" + String(whole).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}
