'use strict';
(function () {
  var I18N = /*I18N-BEGIN*/{"en":{"abuse_h":"Anti-abuse controls C1-C7","award_budget":"Client-side only, $1.50 per 1,000 MAU conservative","award_community":"EN, BM and Chinese posters for WhatsApp and Instagram","award_main":"Full shelter workflow: poster, photo, ROI","award_premium":"Sponsor match card [simulated], money never moves through the app","awards_h":"Award map (real awards only)","banner":"[simulated] Offline demo with a synthetic demo pet only. No money moves through this app; donors use the shelter's own existing payment page.","c1":"C1 No money through the app: donors only use the shelter's own existing payment page.","c2":"C2 Fundraising posters carry a baked-in [simulated] watermark.","c3":"C3 No payment payload in any QR code or share text; captions are text only.","c4":"C4 Similar-text check flags duplicate campaign drafts (word 3-gram Jaccard at least 0.80).","c5":"C5 Local rate limit: at most 20 poster renders per minute on this device.","c6":"C6 Personal data guard: emails and phone numbers are removed from captions.","c7":"C7 Every number is labelled [simulated]; images stay digital (no print or document export).","caption_label":"Caption","ch_ig_portrait":"Instagram portrait","ch_wa_card":"WhatsApp chat card","ch_wa_status":"WhatsApp status","copied":"Caption copied","copy_btn":"Copy caption","demo_photo_btn":"Use synthetic demo photo","dup_btn":"Run similar-text check","dup_flag":"Duplicate flagged","dup_label":"Campaign drafts to compare","dup_none":"No duplicate flagged","enhance_h":"Photo enhancement A/B comparator","lang_label":"Language","pet_name_label":"Demo pet name (synthetic)","poster_adopt":"Adopt {name}","poster_body_adopt":"Vaccinated, friendly and ready for a home.","poster_body_fund":"Illustrative target RM 300 [simulated].","poster_cta":"Message the shelter to meet","poster_fund":"Help {name} get care","poster_h":"One-click WhatsApp and Instagram poster","quality_label":"Photo quality score","quality_note":"Photo guidance only. The adoption model does not use pixels.","rate_limited":"Rate limit reached, wait a minute","roi_break_even":"Break-even donors","roi_donors":"Donors x average gift","roi_fees":"Payment processing fees","roi_fees_match":"Fees with match","roi_gross":"Gross donations","roi_h":"Shelter ROI economics at 1,000 MAU [simulated]","roi_host_cdn":"Hosting, paid CDN per 1,000 MAU","roi_host_cons":"Hosting, conservative budget (used for margin)","roi_host_pages":"Hosting, GitHub Pages","roi_match":"Sponsor match","roi_net":"Net to shelters (margin)","roi_net_match":"Net with match (margin)","roi_note":"[simulated] Source: frozen cost_summary.json (static cached classical target). The margin uses the conservative $1.50 hosting line.","share_btn":"Share or save image","share_note":"Instagram has no web share link: on phones the share sheet opens, on desktop the image is downloaded.","sim_tag":"[simulated]","slider_label":"Before / after split","title":"AI Fur Good v5.4 shelter UX demo","upload_label":"Choose a local photo (stays on this device)","variant_adoption":"Adoption","variant_fund":"Fundraising [simulated]","variant_label":"Poster type","watermark":"[simulated] Illustrative demo"},"ms":{"abuse_h":"Kawalan anti-penyalahgunaan C1-C7","award_budget":"Sisi klien sahaja, $1.50 setiap 1,000 MAU konservatif","award_community":"Poster EN, BM dan Cina untuk WhatsApp dan Instagram","award_main":"Aliran kerja penuh: poster, foto, ROI","award_premium":"Kad padanan penaja [simulasi], wang tidak melalui aplikasi","awards_h":"Peta anugerah (anugerah sebenar sahaja)","banner":"[simulasi] Demo luar talian dengan haiwan demo sintetik sahaja. Tiada wang melalui aplikasi ini; penderma menggunakan halaman bayaran sedia ada milik pusat perlindungan.","c1":"C1 Tiada wang melalui aplikasi: penderma hanya guna halaman bayaran sedia ada pusat perlindungan.","c2":"C2 Poster kutipan dana membawa tera air [simulasi] yang kekal.","c3":"C3 Tiada muatan bayaran dalam kod QR atau teks kongsi; kapsyen teks sahaja.","c4":"C4 Semakan teks serupa menandakan draf kempen pendua (Jaccard 3-gram perkataan sekurang-kurangnya 0.80).","c5":"C5 Had kadar tempatan: maksimum 20 poster seminit pada peranti ini.","c6":"C6 Pelindung data peribadi: e-mel dan nombor telefon dibuang daripada kapsyen.","c7":"C7 Setiap angka dilabel [simulasi]; imej kekal digital (tiada eksport cetakan atau dokumen).","caption_label":"Kapsyen","ch_ig_portrait":"Potret Instagram","ch_wa_card":"Kad sembang WhatsApp","ch_wa_status":"Status WhatsApp","copied":"Kapsyen disalin","copy_btn":"Salin kapsyen","demo_photo_btn":"Guna foto demo sintetik","dup_btn":"Jalankan semakan teks serupa","dup_flag":"Pendua ditanda","dup_label":"Draf kempen untuk dibanding","dup_none":"Tiada pendua ditanda","enhance_h":"Pembanding A/B peningkatan foto","lang_label":"Bahasa","pet_name_label":"Nama haiwan demo (sintetik)","poster_adopt":"Ambil {name} sebagai anak angkat","poster_body_adopt":"Sudah divaksin, mesra dan sedia untuk rumah baharu.","poster_body_fund":"Sasaran ilustrasi RM 300 [simulasi].","poster_cta":"Hubungi pusat perlindungan untuk berjumpa","poster_fund":"Bantu {name} mendapat rawatan","poster_h":"Poster WhatsApp dan Instagram satu klik","quality_label":"Skor kualiti foto","quality_note":"Panduan foto sahaja. Model pengambilan tidak menggunakan piksel.","rate_limited":"Had kadar dicapai, tunggu seminit","roi_break_even":"Penderma pulang modal","roi_donors":"Penderma x purata sumbangan","roi_fees":"Yuran pemprosesan bayaran","roi_fees_match":"Yuran dengan padanan","roi_gross":"Sumbangan kasar","roi_h":"Ekonomi ROI pusat perlindungan pada 1,000 MAU [simulasi]","roi_host_cdn":"Hos, CDN berbayar setiap 1,000 MAU","roi_host_cons":"Hos, bajet konservatif (untuk margin)","roi_host_pages":"Hos, GitHub Pages","roi_match":"Padanan penaja","roi_net":"Bersih kepada pusat perlindungan (margin)","roi_net_match":"Bersih dengan padanan (margin)","roi_note":"[simulasi] Sumber: cost_summary.json beku (sasaran klasik statik bercache). Margin menggunakan baris hos konservatif $1.50.","share_btn":"Kongsi atau simpan imej","share_note":"Instagram tiada pautan kongsi web: di telefon helaian kongsi dibuka, di desktop imej dimuat turun.","sim_tag":"[simulasi]","slider_label":"Pisah sebelum / selepas","title":"Demo UX pusat perlindungan AI Fur Good v5.4","upload_label":"Pilih foto tempatan (kekal dalam peranti ini)","variant_adoption":"Pengambilan anak angkat","variant_fund":"Kutipan dana [simulasi]","variant_label":"Jenis poster","watermark":"[simulasi] Demo ilustrasi"},"zh-Hans":{"abuse_h":"\u9632\u6ee5\u7528\u63a7\u5236 C1-C7","award_budget":"\u7eaf\u5ba2\u6237\u7aef\uff0c\u4fdd\u5b88\u4f30\u7b97\u6bcf 1,000 MAU $1.50","award_community":"\u82f1\u6587\u3001\u9a6c\u6765\u6587\u548c\u4e2d\u6587 WhatsApp / Instagram \u6d77\u62a5","award_main":"\u5b8c\u6574\u6536\u5bb9\u6240\u6d41\u7a0b\uff1a\u6d77\u62a5\u3001\u7167\u7247\u3001ROI","award_premium":"\u8d5e\u52a9\u5546\u914d\u6350\u5361 [\u6a21\u62df]\uff0c\u8d44\u91d1\u4ece\u4e0d\u7ecf\u8fc7\u672c\u5e94\u7528","awards_h":"\u5956\u9879\u5bf9\u5e94\uff08\u4ec5\u9650\u771f\u5b9e\u5956\u9879\uff09","banner":"[\u6a21\u62df] \u79bb\u7ebf\u6f14\u793a\uff0c\u4ec5\u4f7f\u7528\u5408\u6210\u6f14\u793a\u5ba0\u7269\u3002\u672c\u5e94\u7528\u4e0d\u7ecf\u624b\u4efb\u4f55\u8d44\u91d1\uff1b\u6350\u52a9\u8005\u4f7f\u7528\u6536\u5bb9\u6240\u81ea\u5df1\u73b0\u6709\u7684\u4ed8\u6b3e\u9875\u9762\u3002","c1":"C1 \u8d44\u91d1\u4e0d\u7ecf\u672c\u5e94\u7528\uff1a\u6350\u52a9\u8005\u53ea\u4f7f\u7528\u6536\u5bb9\u6240\u81ea\u5df1\u73b0\u6709\u7684\u4ed8\u6b3e\u9875\u9762\u3002","c2":"C2 \u52df\u6350\u6d77\u62a5\u5e26\u6709\u70e7\u5f55\u7684 [\u6a21\u62df] \u6c34\u5370\u3002","c3":"C3 \u4e8c\u7ef4\u7801\u548c\u5206\u4eab\u6587\u5b57\u4e2d\u4e0d\u542b\u4ed8\u6b3e\u4fe1\u606f\uff1b\u6587\u6848\u4ec5\u4e3a\u6587\u5b57\u3002","c4":"C4 \u76f8\u4f3c\u6587\u672c\u68c0\u67e5\u6807\u8bb0\u91cd\u590d\u7684\u52df\u6350\u8349\u7a3f\uff08\u8bcd 3-gram Jaccard \u81f3\u5c11 0.80\uff09\u3002","c5":"C5 \u672c\u5730\u9891\u7387\u9650\u5236\uff1a\u672c\u8bbe\u5907\u6bcf\u5206\u949f\u6700\u591a\u751f\u6210 20 \u5f20\u6d77\u62a5\u3002","c6":"C6 \u4e2a\u4eba\u4fe1\u606f\u4fdd\u62a4\uff1a\u6587\u6848\u4e2d\u7684\u90ae\u7bb1\u548c\u7535\u8bdd\u53f7\u7801\u4f1a\u88ab\u79fb\u9664\u3002","c7":"C7 \u6240\u6709\u6570\u5b57\u5747\u6807\u6ce8 [\u6a21\u62df]\uff1b\u56fe\u7247\u4ec5\u4e3a\u6570\u5b57\u5f62\u5f0f\uff08\u65e0\u6253\u5370\u6216\u6587\u6863\u5bfc\u51fa\uff09\u3002","caption_label":"\u6587\u6848","ch_ig_portrait":"Instagram \u7ad6\u7248","ch_wa_card":"WhatsApp \u804a\u5929\u5361\u7247","ch_wa_status":"WhatsApp \u52a8\u6001","copied":"\u6587\u6848\u5df2\u590d\u5236","copy_btn":"\u590d\u5236\u6587\u6848","demo_photo_btn":"\u4f7f\u7528\u5408\u6210\u6f14\u793a\u7167\u7247","dup_btn":"\u8fd0\u884c\u76f8\u4f3c\u6587\u672c\u68c0\u67e5","dup_flag":"\u5df2\u6807\u8bb0\u91cd\u590d","dup_label":"\u5f85\u5bf9\u6bd4\u7684\u52df\u6350\u8349\u7a3f","dup_none":"\u672a\u53d1\u73b0\u91cd\u590d","enhance_h":"\u7167\u7247\u589e\u5f3a A/B \u5bf9\u6bd4","lang_label":"\u8bed\u8a00","pet_name_label":"\u6f14\u793a\u5ba0\u7269\u540d\u5b57\uff08\u5408\u6210\uff09","poster_adopt":"\u9886\u517b {name}","poster_body_adopt":"\u5df2\u63a5\u79cd\u75ab\u82d7\uff0c\u6027\u683c\u53cb\u5584\uff0c\u7b49\u5f85\u4e00\u4e2a\u5bb6\u3002","poster_body_fund":"\u793a\u610f\u76ee\u6807 RM 300 [\u6a21\u62df]\u3002","poster_cta":"\u8054\u7cfb\u6536\u5bb9\u6240\u9884\u7ea6\u89c1\u9762","poster_fund":"\u5e2e\u52a9 {name} \u83b7\u5f97\u7167\u987e","poster_h":"\u4e00\u952e\u751f\u6210 WhatsApp \u548c Instagram \u6d77\u62a5","quality_label":"\u7167\u7247\u8d28\u91cf\u5206","quality_note":"\u4ec5\u4f5c\u62cd\u7167\u6307\u5bfc\u3002\u9886\u517b\u6a21\u578b\u4e0d\u4f7f\u7528\u50cf\u7d20\u3002","rate_limited":"\u5df2\u8fbe\u9891\u7387\u4e0a\u9650\uff0c\u8bf7\u7a0d\u5019\u4e00\u5206\u949f","roi_break_even":"\u76c8\u4e8f\u5e73\u8861\u6350\u52a9\u4eba\u6570","roi_donors":"\u6350\u52a9\u4eba\u6570 x \u5e73\u5747\u6350\u6b3e","roi_fees":"\u652f\u4ed8\u5904\u7406\u8d39","roi_fees_match":"\u542b\u914d\u6350\u7684\u8d39\u7528","roi_gross":"\u6350\u6b3e\u603b\u989d","roi_h":"\u6536\u5bb9\u6240 ROI \u7ecf\u6d4e\u6d4b\u7b97\uff081,000 MAU\uff09[\u6a21\u62df]","roi_host_cdn":"\u6258\u7ba1\uff0c\u4ed8\u8d39 CDN\uff08\u6bcf 1,000 MAU\uff09","roi_host_cons":"\u6258\u7ba1\uff0c\u4fdd\u5b88\u9884\u7b97\uff08\u7528\u4e8e\u5229\u6da6\u7387\uff09","roi_host_pages":"\u6258\u7ba1\uff0cGitHub Pages","roi_match":"\u8d5e\u52a9\u5546\u914d\u6350","roi_net":"\u6536\u5bb9\u6240\u51c0\u5f97\uff08\u5229\u6da6\u7387\uff09","roi_net_match":"\u542b\u914d\u6350\u51c0\u5f97\uff08\u5229\u6da6\u7387\uff09","roi_note":"[\u6a21\u62df] \u6765\u6e90\uff1a\u51bb\u7ed3\u7684 cost_summary.json\uff08\u9759\u6001\u7f13\u5b58\u7ecf\u5178\u76ee\u6807\u67b6\u6784\uff09\u3002\u5229\u6da6\u7387\u91c7\u7528\u4fdd\u5b88\u7684 $1.50 \u6258\u7ba1\u6210\u672c\u3002","share_btn":"\u5206\u4eab\u6216\u4fdd\u5b58\u56fe\u7247","share_note":"Instagram \u6ca1\u6709\u7f51\u9875\u5206\u4eab\u94fe\u63a5\uff1a\u624b\u673a\u4e0a\u4f1a\u6253\u5f00\u5206\u4eab\u9762\u677f\uff0c\u7535\u8111\u4e0a\u4f1a\u4e0b\u8f7d\u56fe\u7247\u3002","sim_tag":"[\u6a21\u62df]","slider_label":"\u524d\u540e\u5bf9\u6bd4\u5206\u5272","title":"AI Fur Good v5.4 \u6536\u5bb9\u6240\u4f53\u9a8c\u6f14\u793a","upload_label":"\u9009\u62e9\u672c\u5730\u7167\u7247\uff08\u4fdd\u7559\u5728\u672c\u8bbe\u5907\uff09","variant_adoption":"\u9886\u517b","variant_fund":"\u52df\u6350 [\u6a21\u62df]","variant_label":"\u6d77\u62a5\u7c7b\u578b","watermark":"[\u6a21\u62df] \u793a\u610f\u6f14\u793a"}}/*I18N-END*/;
  var ECON = /*ECON-BEGIN*/{"avg_donation_usd":"12.00","break_even_donors":"1","break_even_donors_with_match":"1","donors":"25","fees_usd":"16.20","fees_with_match_usd":"17.81","gross_usd":"300.00","gross_with_match_usd":"345.00","hosting_usd":"1.50","infra_total_usd":"1.50","margin_pct":"94.1","margin_with_match_pct":"94.4","match_ratio_pct":"15","match_usd":"45.00","net_usd":"282.30","net_with_match_usd":"325.69"}/*ECON-END*/;
  var CHANNELS = {"ig_portrait":{"h":1350,"q":"0.92","w":1080},"wa_card":{"h":1080,"q":"0.90","w":1080},"wa_status":{"h":1920,"q":"0.90","w":1080}};
  var DEMO_PET = "Mochi";
  var EMAIL_RE = new RegExp('(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\\.[A-Za-z0-9-]{1,63}){1,8}', 'g');
  var PHONE_RE = new RegExp('(?<![0-9+])\\+?[0-9][0-9 ().\\u00a0\\u2010-\\u2015\\u2212-]{5,24}[0-9]', 'g');
  var ISO_DATE_RE = new RegExp('^[0-9]{4}[-./\\u2010-\\u2015\\u2212][0-9]{1,2}[-./\\u2010-\\u2015\\u2212][0-9]{1,2}$');
  var WORD_RE = new RegExp('[a-z0-9]{1,40}|[\\u4e00-\\u9fff]', 'g');
  var NAME_RE = /^[A-Za-z][A-Za-z ]{0,15}$/;
  var state = { locale: 'en', channel: 'wa_status', renders: [] };

  function t(key) {
    var table = I18N[state.locale] || I18N.en;
    return Object.prototype.hasOwnProperty.call(table, key) ? table[key] : I18N.en[key];
  }
  function byId(id) { return document.getElementById(id); }
  function setText(el, s) { if (el) { el.textContent = String(s); } }

  function redactPhone(m) {
    var digits = m.replace(/[^0-9]/g, '').length;
    if (digits < 7 || ISO_DATE_RE.test(m)) { return m; }
    return '[removed]';
  }
  function redactPII(text) {
    return String(text).replace(EMAIL_RE, '[removed]').replace(PHONE_RE, redactPhone);
  }
  function shingles(text) {
    var words = (String(text).toLowerCase().match(WORD_RE) || []).slice(0, 2000);
    var out = {};
    if (words.length < 3) { if (words.length) { out[words.join(' ')] = 1; } return out; }
    for (var i = 0; i + 2 < words.length; i++) { out[words[i] + ' ' + words[i + 1] + ' ' + words[i + 2]] = 1; }
    return out;
  }
  function similarity(a, b) {
    var sa = shingles(a), sb = shingles(b), inter = 0, uni = 0, k;
    for (k in sa) { if (Object.prototype.hasOwnProperty.call(sa, k)) { uni++; if (Object.prototype.hasOwnProperty.call(sb, k)) { inter++; } } }
    for (k in sb) { if (Object.prototype.hasOwnProperty.call(sb, k) && !Object.prototype.hasOwnProperty.call(sa, k)) { uni++; } }
    return uni ? inter / uni : 0;
  }
  function rateLimitOk() {
    var now = Date.now();
    state.renders = state.renders.filter(function (x) { return now - x < 60000; });
    if (state.renders.length >= 20) { return false; }
    state.renders.push(now);
    return true;
  }
  function petName() {
    var v = String(byId('pet-name').value || '').trim();
    v = redactPII(v);
    return NAME_RE.test(v) ? v : DEMO_PET;
  }

  function applyLocale(loc) {
    if (!Object.prototype.hasOwnProperty.call(I18N, loc)) { return; }
    state.locale = loc;
    document.documentElement.lang = loc;
    var nodes = document.querySelectorAll('[data-i18n]');
    for (var i = 0; i < nodes.length; i++) { setText(nodes[i], t(nodes[i].getAttribute('data-i18n'))); }
    var btns = document.querySelectorAll('button.lang');
    for (var j = 0; j < btns.length; j++) { btns[j].setAttribute('aria-pressed', btns[j].getAttribute('data-locale') === loc ? 'true' : 'false'); }
    renderPoster();
  }

  function wrapLines(ctx, text, maxW) {
    var cjk = /[\u3000-\u9fff\uff00-\uffef]/.test(text);
    var units = cjk ? Array.from(text) : text.split(' ');
    var lines = [], cur = '';
    for (var i = 0; i < units.length; i++) {
      var next = cur ? (cjk ? cur + units[i] : cur + ' ' + units[i]) : units[i];
      if (ctx.measureText(next).width > maxW && cur) { lines.push(cur); cur = units[i]; } else { cur = next; }
    }
    if (cur) { lines.push(cur); }
    return lines;
  }

  function drawPoster(canvas, w, h) {
    var ctx = canvas.getContext('2d');
    var fund = byId('variant').value === 'fund';
    var name = petName();
    canvas.width = w; canvas.height = h;
    ctx.fillStyle = fund ? '#14324a' : '#0b6e4f';
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = '#f4e3c1';
    ctx.beginPath(); ctx.arc(w / 2, h * 0.34, w * 0.22, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#c98b4a';
    ctx.beginPath(); ctx.arc(w / 2 - w * 0.14, h * 0.2, w * 0.07, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.arc(w / 2 + w * 0.14, h * 0.2, w * 0.07, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    var y = h * 0.6;
    ctx.font = '800 76px system-ui, sans-serif';
    var head = t(fund ? 'poster_fund' : 'poster_adopt').replace('{name}', name);
    wrapLines(ctx, head, w * 0.86).forEach(function (ln) { ctx.fillText(ln, w / 2, y); y += 84; });
    ctx.font = '600 40px system-ui, sans-serif';
    wrapLines(ctx, t(fund ? 'poster_body_fund' : 'poster_body_adopt'), w * 0.86).forEach(function (ln) { ctx.fillText(ln, w / 2, y); y += 48; });
    ctx.font = '800 44px system-ui, sans-serif';
    wrapLines(ctx, t('poster_cta'), w * 0.86).forEach(function (ln) { ctx.fillText(ln, w / 2, y + 12); y += 52; });
    if (fund) {
      ctx.save();
      ctx.translate(w / 2, h / 2); ctx.rotate(-Math.PI / 7);
      ctx.globalAlpha = 0.28; ctx.font = '800 64px system-ui, sans-serif';
      ctx.fillText(t('watermark'), 0, 0);
      ctx.restore();
    }
    ctx.font = '600 24px system-ui, sans-serif';
    ctx.fillText(t('watermark'), w / 2, h - 48);
  }

  function caption() {
    var fund = byId('variant').value === 'fund';
    var name = petName();
    var parts = [t(fund ? 'poster_fund' : 'poster_adopt').replace('{name}', name),
      t(fund ? 'poster_body_fund' : 'poster_body_adopt'), t('poster_cta'), t('watermark')];
    return redactPII(parts.join(' - '));
  }

  function renderPoster() {
    var c = CHANNELS[state.channel];
    var canvas = byId('poster-canvas');
    if (!c || !canvas) { return; }
    if (!rateLimitOk()) { setText(byId('poster-status'), t('rate_limited')); return; }
    drawPoster(canvas, c.w, c.h);
    setText(byId('poster-status'), '');
    byId('caption').value = caption();
    var btns = document.querySelectorAll('button.channel');
    for (var i = 0; i < btns.length; i++) { btns[i].setAttribute('aria-pressed', btns[i].getAttribute('data-channel') === state.channel ? 'true' : 'false'); }
  }

  function shareOrSave() {
    var c = CHANNELS[state.channel];
    var canvas = byId('poster-canvas');
    var fname = 'aifurgood-' + state.channel + '-' + state.locale + '.jpg';
    canvas.toBlob(function (blob) {
      if (!blob) { return; }
      var file = null;
      try { file = new File([blob], fname, { type: 'image/jpeg' }); } catch (e) { file = null; }
      if (file && navigator.canShare && navigator.canShare({ files: [file] })) {
        navigator.share({ files: [file], text: caption() }).catch(function () {});
        return;
      }
      var a = document.createElement('a');
      a.download = fname;
      a.href = URL.createObjectURL(blob);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
    }, 'image/jpeg', Number(c.q));
  }

  function copyCaption() {
    var text = caption();
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { setText(byId('poster-status'), t('copied')); }, function () {});
    }
  }

  /* Photo enhancement A/B comparator (all pixels stay on the device). */
  var ab = { before: null, after: null };

  function demoPhoto() {
    var c = document.createElement('canvas');
    c.width = 480; c.height = 360;
    var x = c.getContext('2d');
    var g = x.createLinearGradient(0, 0, 480, 360);
    g.addColorStop(0, '#3a3128'); g.addColorStop(1, '#5c4e3e');
    x.fillStyle = g; x.fillRect(0, 0, 480, 360);
    x.fillStyle = '#8f7556';
    x.beginPath(); x.ellipse(240, 200, 120, 100, 0, 0, Math.PI * 2); x.fill();
    x.beginPath(); x.arc(170, 110, 38, 0, Math.PI * 2); x.arc(310, 110, 38, 0, Math.PI * 2); x.fill();
    x.fillStyle = '#211a14';
    x.beginPath(); x.arc(200, 185, 12, 0, Math.PI * 2); x.arc(280, 185, 12, 0, Math.PI * 2); x.fill();
    return x.getImageData(0, 0, 480, 360);
  }

  function enhance(img) {
    var d = img.data, n = d.length, out = new Uint8ClampedArray(n);
    var sum = [0, 0, 0], lo = 255, hi = 0, i, c, v;
    for (i = 0; i < n; i += 4) {
      sum[0] += d[i]; sum[1] += d[i + 1]; sum[2] += d[i + 2];
      v = (d[i] * 299 + d[i + 1] * 587 + d[i + 2] * 114) / 1000;
      if (v < lo) { lo = v; } if (v > hi) { hi = v; }
    }
    var px = n / 4, mean = (sum[0] + sum[1] + sum[2]) / (3 * px);
    var gain = [mean / Math.max(1, sum[0] / px), mean / Math.max(1, sum[1] / px), mean / Math.max(1, sum[2] / px)];
    var span = Math.max(16, hi - lo);
    for (i = 0; i < n; i += 4) {
      for (c = 0; c < 3; c++) { out[i + c] = ((d[i + c] * gain[c]) - lo) * 255 / span; }
      out[i + 3] = d[i + 3];
    }
    return new ImageData(out, img.width, img.height);
  }

  function quality(img) {
    var d = img.data, w = img.width, h = img.height, x, y, i, l, sum = 0, sq = 0, edge = 0, cnt = 0;
    for (y = 1; y < h - 1; y += 2) {
      for (x = 1; x < w - 1; x += 2) {
        i = (y * w + x) * 4;
        l = (d[i] * 299 + d[i + 1] * 587 + d[i + 2] * 114) / 1000;
        var r = (d[i + 4] * 299 + d[i + 5] * 587 + d[i + 6] * 114) / 1000;
        sum += l; sq += l * l; edge += Math.abs(l - r); cnt++;
      }
    }
    if (!cnt) { return 0; }
    var mean = sum / cnt, sd = Math.sqrt(Math.max(0, sq / cnt - mean * mean));
    var exposure = 1 - Math.min(1, Math.abs(mean - 128) / 128);
    var contrast = Math.min(1, sd / 64);
    var sharp = Math.min(1, (edge / cnt) / 12);
    var size = Math.min(1, (w * h) / (640 * 480));
    return Math.round(100 * (0.3 * exposure + 0.3 * contrast + 0.3 * sharp + 0.1 * size));
  }

  function drawAB() {
    var canvas = byId('ab-canvas');
    if (!ab.before || !canvas) { return; }
    var s = Number(byId('ab-slider').value);
    var w = ab.before.width, h = ab.before.height, split = Math.round(w * s / 100);
    canvas.width = w; canvas.height = h;
    var ctx = canvas.getContext('2d');
    ctx.putImageData(ab.after, 0, 0);
    ctx.putImageData(ab.before, 0, 0, 0, 0, split, h);
    ctx.fillStyle = '#ffffff'; ctx.fillRect(split - 1, 0, 2, h);
    var qb = quality(ab.before), qa = quality(ab.after);
    var label = 'A ' + qb + ' / B ' + qa + ' ' + t('sim_tag');
    setText(byId('quality-out'), label);
    byId('ab-slider').setAttribute('aria-valuetext', s + '%, ' + label);
  }

  function loadAB(img) {
    ab.before = img; ab.after = enhance(img); drawAB();
  }

  function onFile(ev) {
    var f = ev.target.files && ev.target.files[0];
    if (!f || !/^image\/(png|jpeg)$/.test(f.type) || f.size > 16 * 1024 * 1024) { return; }
    var url = URL.createObjectURL(f);
    var im = new Image();
    im.onload = function () {
      var sc = Math.min(1, 960 / Math.max(im.width, im.height));
      var c = document.createElement('canvas');
      c.width = Math.max(1, Math.round(im.width * sc)); c.height = Math.max(1, Math.round(im.height * sc));
      var x = c.getContext('2d'); x.drawImage(im, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      loadAB(x.getImageData(0, 0, c.width, c.height));
    };
    im.onerror = function () { URL.revokeObjectURL(url); };
    im.src = url;
  }

  function onDup() {
    var s = similarity(byId('dup-a').value, byId('dup-b').value);
    setText(byId('dup-out'), (s >= 0.8 ? t('dup_flag') : t('dup_none')) + ' (' + s.toFixed(2) + ')');
  }

  function init() {
    var langs = document.querySelectorAll('button.lang');
    for (var i = 0; i < langs.length; i++) { langs[i].addEventListener('click', function (e) { applyLocale(e.currentTarget.getAttribute('data-locale')); }); }
    var chans = document.querySelectorAll('button.channel');
    for (var j = 0; j < chans.length; j++) { chans[j].addEventListener('click', function (e) { state.channel = e.currentTarget.getAttribute('data-channel'); renderPoster(); }); }
    var timer = null;
    function deb() { if (timer) { clearTimeout(timer); } timer = setTimeout(renderPoster, 250); }
    byId('pet-name').addEventListener('input', deb);
    byId('variant').addEventListener('change', renderPoster);
    byId('share-btn').addEventListener('click', shareOrSave);
    byId('copy-btn').addEventListener('click', copyCaption);
    byId('photo-file').addEventListener('change', onFile);
    byId('demo-photo').addEventListener('click', function () { loadAB(demoPhoto()); });
    byId('ab-slider').addEventListener('input', drawAB);
    byId('dup-btn').addEventListener('click', onDup);
    applyLocale('en');
    loadAB(demoPhoto());
  }
  document.addEventListener('DOMContentLoaded', init);
}());
