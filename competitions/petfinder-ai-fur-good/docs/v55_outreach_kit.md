# AI Fur Good v5.5: shelter outreach kit

- Audience: Malaysian rescue shelters and volunteer groups that already list pets publicly.
- Channel: the human project owner only, using each shelter's own published contact route. Zero automated
  sends, zero scraping, zero bulk messages.
- First milestone: a shelter agreeing to a baseline period. No outcome is claimed before the pilot ends.
- Protocol: docs/v55_pilot_protocol.md (pre-registered metrics M7 to M11).
- Copy status: EN is the source text. BM and ZH are flagged NEEDS_NATIVE_REVIEW and must be checked by a
  native speaker before any shelter sees them.

## 1. One-page consent and pilot explainer

Each language has the same eight items, [C1] to [C8].

### EN

- [C1] AI Fur Good is a free, offline helper for adoption posters. It runs in the browser on your own device and
  needs no account.
- [C2] Photos and listing text stay on your device. Nothing is uploaded and no personal data leaves the shelter.
- [C3] We ask only for optional weekly counts (five numbers) for a 4-week baseline and then 4 pilot weeks.
- [C4] The step timer is optional. It runs on your device, is never stored and resets when the page reloads.
- [C5] The tool never handles money and we will never ask for payment or bank details.
- [C6] We make no claims about results. Findings are shared only as totals and only if you agree. Your shelter
  is not named unless you ask for that in writing.
- [C7] You can stop at any time without a reason. We then delete every copy of your sheet.
- [C8] Risk labels are statistical estimates, never a judgement of any animal. You can hide them completely.

### BM (NEEDS_NATIVE_REVIEW)

- [C1] AI Fur Good ialah pembantu poster pengambilan haiwan yang percuma dan luar talian. Ia berjalan dalam
  pelayar pada peranti anda sendiri dan tidak memerlukan akaun.
- [C2] Foto dan teks senarai kekal pada peranti anda. Tiada apa-apa dimuat naik dan tiada data peribadi
  meninggalkan pusat perlindungan.
- [C3] Kami hanya meminta kiraan mingguan pilihan (lima nombor) untuk tempoh asas 4 minggu dan kemudian 4
  minggu rintis.
- [C4] Pemasa langkah adalah pilihan. Ia berjalan pada peranti anda, tidak pernah disimpan dan ditetapkan
  semula apabila halaman dimuat semula.
- [C5] Alat ini tidak pernah mengendalikan wang dan kami tidak akan meminta butiran pembayaran atau bank.
- [C6] Kami tidak membuat sebarang dakwaan tentang hasil. Dapatan dikongsi sebagai jumlah sahaja dan hanya jika
  anda bersetuju. Nama pusat anda tidak disebut melainkan anda memintanya secara bertulis.
- [C7] Anda boleh berhenti bila-bila masa tanpa memberi sebab. Kami kemudian memadam setiap salinan helaian anda.
- [C8] Label risiko ialah anggaran statistik, bukan penilaian terhadap mana-mana haiwan. Anda boleh
  menyembunyikannya sepenuhnya.

### ZH (NEEDS_NATIVE_REVIEW)

Encoding note: this section is the only non-ASCII text in the v5.5 files. It is UTF-8 Simplified Chinese,
because a shelter cannot use a romanised consent text; scripts/v55_verify.py allows only CJK ideographs and
CJK or full-width punctuation here, and only inside this section.

- [C1] AI Fur Good 是一个免费的离线领养海报助手。它在您自己设备的浏览器中运行，无需注册账户。
- [C2] 照片和列表文字都保留在您的设备上。不会上传任何内容，也没有任何个人数据离开收容所。
- [C3] 我们只请求可选的每周统计（五个数字），先进行 4 周基线期，再进行 4 周试点。
- [C4] 步骤计时器是可选的。它在您的设备上运行，从不保存，页面刷新后即清零。
- [C5] 本工具从不经手资金，我们也绝不会索取付款或银行信息。
- [C6] 我们不对结果作任何宣称。结果只以汇总数字分享，且须经您同意。除非您书面要求，否则不会公开贵收容所的名称。
- [C7] 您可以随时停止，无需说明理由。之后我们会删除您统计表的所有副本。
- [C8] 风险标签只是统计估计，绝不是对任何动物的评判。您可以完全隐藏这些标签。

## 2. Weekly aggregate count sheet

Counts only. Every column is optional. There is no column for names, contact details, payments or
pet-level records, and the sheet is never pre-filled.

| week | listings_flagged | posters_made | adoptions_reported | minutes_logged | gifts_linked_to_posters |
|---|---|---|---|---|---|
| baseline week 1 | | | | | |
| baseline week 2 | | | | | |
| baseline week 3 | | | | | |
| baseline week 4 | | | | | |
| pilot week 1 | | | | | |
| pilot week 2 | | | | | |
| pilot week 3 | | | | | |
| pilot week 4 | | | | | |

## 3. Withdrawal note

You may stop at any time. No reason is needed. Every copy of your sheet is deleted and the deletion is
confirmed to you in writing. Stopping is never reported as a result.

## 4. Ethics list

- No fabricated partners, quotes, outcomes or donations; every example stays synthetic and labelled.
- No scraping, probing or automated requests to live listing pages or their interfaces.
- Outreach by the human project owner only, after reading each shelter's own contact policy; consent first.
- Only weekly totals are shared, and only if the shelter agrees; no personal data leaves the shelter.
- Risk labels describe a statistical estimate, never a judgement of the pet; shelters may hide them.
- Fundraising posters keep the [simulated] mark in the demo; the page never handles money.
- Volunteer time is a cost: the pilot records it instead of assuming the tool saves it.

## 5. Forbidden content

- Any payment field or payment request.
- Any personal contact data of adopters, donors or volunteers.
- Any claim of results before the pilot ends.
- Any non-academic identity, affiliation or account handle.
