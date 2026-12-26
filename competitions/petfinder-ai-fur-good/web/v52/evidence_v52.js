/**
 * v5.2 preview: Judge Evidence & Verification Dossier. Pure helpers (exported for Node tests) plus a DOM
 * mount that builds the table with createElement/textContent only (no innerHTML).
 *
 * Nothing here is a new metric. Every value comes either from the sealed v5.1 engine constants
 * (../v51/v51_engine.js: VERIFIED_METRICS_V51, SEALED_BUNDLE_V51_SHA256) or from RELEASE_PINS below, each of
 * which is quoted from writeup/WRITEUP_V51.md at the cited section. Live checks are measured in the browser.
 */

/** Values quoted verbatim from WRITEUP_V51.md (header, section 3 and section 6). */
export const RELEASE_PINS = Object.freeze({
  model_commit: "bb04c28c3c21",
  docs_commit: "11b49a27979a6cf1efd2c1dba9defa20dfc0e754",
  leak: Object.freeze({ rescuer_found: 0, rescuer_total: 5595, pet_found: 0, pet_total: 14993 }),
  simhash_15k: Object.freeze({ median_ms: 119.8, p95_ms: 133.8, runs: 21 }),
  track_a_gates: Object.freeze({ slope: Object.freeze([0.92, 1.08]), ece: 0.01 }),
});

const REPO_BLOB = `https://github.com/luohu-arch/petfinder-ai-fur-good/blob/${RELEASE_PINS.docs_commit}/competitions/petfinder-ai-fur-good/`;
export const LINKS = Object.freeze({
  writeup: REPO_BLOB + "writeup/WRITEUP_V51.md",
  engine: REPO_BLOB + "web/v51/v51_engine.js",
  notebook: "https://www.kaggle.com/code/kaee0088/petfinder-v51-cpu-repro",
});

/** Linear thousands separator (Item 418 N-1: replaces a lookahead regex that was quadratic on huge inputs). */
export function fmtInt(n) {
  const s = String(n);
  const neg = s.startsWith("-");
  const d = neg ? s.slice(1) : s;
  if (!/^[0-9]+$/.test(d)) return s;
  const parts = [];
  for (let i = d.length; i > 0; i -= 3) parts.push(d.slice(Math.max(0, i - 3), i));
  return (neg ? "-" : "") + parts.reverse().join(",");
}
const f4 = (x) => Number(x).toFixed(4);

/** Same-origin check for one resource URL; data:/blob: and unparsable names never count as external. */
export function isExternal(name, origin) {
  let u;
  try {
    u = new URL(String(name), origin);
  } catch (_) {
    return false;
  }
  if (u.protocol === "data:" || u.protocol === "blob:") return false;
  return u.origin !== origin;
}

/** Count resource-timing entries that left this origin (live, read-only). */
export function countExternalResources(win) {
  try {
    const entries = win.performance && win.performance.getEntriesByType ? win.performance.getEntriesByType("resource") : [];
    const origin = win.location.origin;
    return entries.filter((e) => isExternal(e.name, origin)).length;
  } catch (_) {
    return 0;
  }
}

/** Live bundle status: "match" | "fail" | "na" (no SubtleCrypto) | "pending". */
export function bundleLiveKey({ integrity, bundleReady, loadFailed, pinned }) {
  if (integrity) return integrity === pinned ? "v52.ev_live_match" : "v52.ev_live_fail";
  if (bundleReady) return "v52.ev_live_na";
  if (loadFailed) return "v52.ev_live_fail";
  return "v52.ev_live_pending";
}

/**
 * Dossier rows. `E51` is the sealed v5.1 engine module; `live` = {integrity, bundleReady, loadFailed,
 * external, offline}. Each row: {id, label:[key, vars], value, live?:[key, vars], source:[key, vars], href}.
 */
export function evidenceRows(E51, live = {}) {
  const M = E51.VERIFIED_METRICS_V51;
  const P = RELEASE_PINS;
  return [
    {
      id: "bundle",
      label: ["v52.ev_bundle", { algo: "SHA-256" }],
      value: `${E51.SEALED_BUNDLE_V51_SHA256} · ${fmtInt(E51.SEALED_BUNDLE_V51_BYTES)} B`,
      live: [bundleLiveKey({ ...live, pinned: E51.SEALED_BUNDLE_V51_SHA256 }), {}],
      source: ["v52.src_notebook", { nb: "Kaggle, CPU" }],
      href: LINKS.notebook,
    },
    { id: "commit", label: ["v52.ev_commit", {}], value: P.model_commit, source: ["v52.src_writeup_head", {}], href: LINKS.writeup },
    {
      id: "ge3",
      label: ["v52.ev_ge3", { metric: "AUC" }],
      value: `${f4(M.ge3_teacher)} / ${f4(M.ge3_batch)} / ${f4(M.ge3_listing)}`,
      source: ["v52.src_writeup", { n: "2" }],
      href: LINKS.writeup,
    },
    {
      id: "eq4",
      label: ["v52.ev_eq4", { metric: "AUC" }],
      value: `${f4(M.eq4_batch.auc)} [${f4(M.eq4_batch.ci[0])}–${f4(M.eq4_batch.ci[1])}] / ${f4(M.eq4_listing.auc)} [${f4(M.eq4_listing.ci[0])}–${f4(M.eq4_listing.ci[1])}]`,
      source: ["v52.src_writeup", { n: "2" }],
      href: LINKS.writeup,
    },
    {
      id: "loso",
      label: ["v52.ev_loso", { state: "Selangor" }],
      value: `${f4(M.eq4_loso_selangor.batch)} / ${f4(M.eq4_loso_selangor.listing)} · n = ${fmtInt(M.eq4_loso_selangor.rows)}`,
      source: ["v52.src_code", { file: "v51_engine.js" }],
      href: LINKS.engine,
    },
    {
      id: "calibration",
      label: ["v52.ev_cal", { prev: "v5" }],
      value: `${M.track_a.slope_median.toFixed(3)} ∉ [${P.track_a_gates.slope[0].toFixed(2)}, ${P.track_a_gates.slope[1].toFixed(2)}] · ${f4(M.track_a.ece_nested)} > ${P.track_a_gates.ece.toFixed(3)}`,
      source: ["v52.src_writeup", { n: "3" }],
      href: LINKS.writeup,
    },
    { id: "parity", label: ["v52.ev_parity", { py: "Python" }], value: `|Δz| ≤ ${M.js_parity_max_dz}`, source: ["v52.src_writeup", { n: "7" }], href: LINKS.writeup },
    {
      id: "leak",
      label: ["v52.ev_leak", {}],
      value: `${P.leak.rescuer_found} / ${fmtInt(P.leak.rescuer_total)} · ${P.leak.pet_found} / ${fmtInt(P.leak.pet_total)}`,
      source: ["v52.src_writeup", { n: "3" }],
      href: LINKS.writeup,
    },
    {
      id: "speed",
      label: ["v52.ev_speed", { p95: "p95" }],
      value: `${P.simhash_15k.median_ms.toFixed(1)} ms / ${P.simhash_15k.p95_ms.toFixed(1)} ms · ${P.simhash_15k.runs} runs`,
      source: ["v52.src_writeup", { n: "6" }],
      href: LINKS.writeup,
    },
    { id: "external", label: ["v52.ev_external", {}], value: String(Number(live.external) || 0), source: ["v52.src_live", {}], href: "" },
    { id: "offline", label: ["v52.ev_offline", {}], value: "", live: [live.offline ? "v52.ev_offline_on" : "v52.ev_offline_off", {}], source: ["v52.src_live", {}], href: "" },
    { id: "partner", label: ["v52.ev_partner", {}], value: "", live: ["v52.ev_partner_none", {}], source: ["v52.src_writeup", { n: "5" }], href: LINKS.writeup },
  ];
}

/** Render rows into #evidence-body (row headers use scope="row"); returns the number of rows mounted. */
export function mountEvidence(doc, rows, t, { ver = "v5.1" } = {}) {
  const body = doc.getElementById("evidence-body");
  if (!body) return 0;
  const intro = doc.getElementById("ev-intro");
  if (intro) intro.textContent = t("v52.ev_intro", { ver });
  body.textContent = "";
  for (const r of rows) {
    const tr = doc.createElement("tr");
    tr.dataset.ev = r.id;
    const th = doc.createElement("th");
    th.scope = "row";
    th.textContent = t(r.label[0], r.label[1]);
    tr.appendChild(th);
    const td = doc.createElement("td");
    if (r.value) {
      const code = doc.createElement("code");
      code.className = "ev-value";
      code.textContent = r.value;
      td.appendChild(code);
    }
    if (r.live) {
      const s = doc.createElement("span");
      s.className = "ev-live";
      s.dataset.state = r.live[0].split(".").pop();
      s.textContent = t(r.live[0], r.live[1]);
      td.appendChild(s);
    }
    tr.appendChild(td);
    const src = doc.createElement("td");
    const label = t(r.source[0], r.source[1]);
    if (r.href) {
      const a = doc.createElement("a");
      a.href = r.href;
      a.rel = "noopener noreferrer";
      a.target = "_blank";
      a.textContent = label;
      src.appendChild(a);
    } else {
      src.textContent = label;
    }
    tr.appendChild(src);
    body.appendChild(tr);
  }
  return rows.length;
}
