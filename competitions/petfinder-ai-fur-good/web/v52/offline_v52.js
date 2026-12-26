/**
 * v5.2 preview: offline shelter drill and privacy page (offline.html). Trilingual via trV52; the offline
 * copy is opt-in (sw_v52.js is registered only on a button tap) and can be removed in one tap.
 * Readiness check = every precache_v52.json entry present in the cache + SHA-256 of the cached model bundle
 * equal to the sealed v5.1 pin. Same-origin only; no innerHTML.
 */
import * as I18N from "../v5/i18n_v5.js";
import { SEALED_BUNDLE_V51_SHA256 } from "../v51/v51_engine.js";
import { trV52 } from "./i18n_v52_app.js";

export const MANIFEST_URL = "./precache_v52.json";
export const SW_URL = "./sw_v52.js";
export const COST_LABEL = "$0";

/** Pure summary of a readiness check (exported for Node tests). */
export function readinessSummary({ saved, total, bundleSha }) {
  const match = bundleSha === SEALED_BUNDLE_V51_SHA256;
  if (saved === total && total > 0 && match) return { state: "ready", key: "v52o.st_ready", vars: { saved, total }, statusKey: "v52o.st_match" };
  if (saved === total && total > 0) return { state: "partial", key: "v52o.st_ready", vars: { saved, total }, statusKey: "v52o.st_mismatch" };
  return { state: "partial", key: "v52o.st_partial", vars: { saved, total }, statusKey: null };
}

/** Only caches created by sw_v52.js carry this prefix; removal never touches any other cache. */
export const CACHE_PREFIX = "furgood-v52-";
export const isV52Cache = (name) => typeof name === "string" && name.startsWith(CACHE_PREFIX);

function hex(buf) {
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function boot(doc, win) {
  const $ = (id) => doc.getElementById(id);
  const storage = I18N.getBrowserStorage(win) || I18N.createMemoryStorage();
  const init = I18N.resolveInitialLocale({ search: win.location.search, storage, languages: win.navigator.languages || [] });
  const state = { locale: init.locale, status: null };
  const t = (key, vars) => trV52(state.locale, key, vars);
  const supported = !!(win.isSecureContext && win.navigator.serviceWorker && win.caches);

  function setStatus(s) {
    state.status = s;
    const p = $("offline-status");
    if (!s) {
      p.textContent = "";
      delete p.dataset.state;
      return;
    }
    p.dataset.state = s.state;
    const vars = { ...(s.vars || {}) };
    if (s.statusKey) vars.status = t(s.statusKey);
    p.textContent = t(s.key, vars);
  }

  function applyDom() {
    doc.documentElement.lang = I18N.LOCALE_META[state.locale].htmlLang;
    for (const node of doc.querySelectorAll("[data-i18n]")) node.textContent = t(node.getAttribute("data-i18n"));
    for (const node of doc.querySelectorAll("[data-i18n-attr]")) {
      for (const pair of String(node.getAttribute("data-i18n-attr")).split(";")) {
        const i = pair.indexOf(":");
        if (i <= 0) continue;
        const attr = pair.slice(0, i).trim();
        if (/^on/i.test(attr) || attr === "style" || attr === "src" || attr === "href") continue;
        node.setAttribute(attr, t(pair.slice(i + 1).trim()));
      }
    }
    for (const code of I18N.LOCALES) {
      const b = $(I18N.LOCALE_META[code].buttonId);
      if (b) b.setAttribute("aria-pressed", code === state.locale ? "true" : "false");
    }
    $("preview-badge").textContent = t("v52.preview_banner", { path: "/v51/" });
    $("row-csv").textContent = t("v52o.row_csv", { ext: ".csv" });
    $("feas-body").textContent = t("v52o.feas_body", { law: "PDPA 2010" });
    $("cost-body").textContent = t("v52o.cost_body", { cost: COST_LABEL });
    if (state.status) setStatus(state.status);
  }
  function setLocale(code) {
    const next = I18N.normalizeLocale(code);
    if (!next) return;
    state.locale = next;
    I18N.writeStoredLocale(storage, next);
    applyDom();
    $("lang-status").textContent = t("lang.switched");
  }
  $("lang-en").addEventListener("click", () => setLocale("en"));
  $("lang-bm").addEventListener("click", () => setLocale("ms"));
  $("lang-zh").addEventListener("click", () => setLocale("zh-Hans"));

  async function readManifest() {
    const res = await win.fetch(MANIFEST_URL, { cache: "no-store", credentials: "same-origin" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    return res.json();
  }

  async function check() {
    if (!supported) {
      setStatus({ state: "unsupported", key: "v52o.st_unsupported", vars: { sw: "Service Worker" } });
      return null;
    }
    const m = await readManifest();
    const keys = await win.caches.keys();
    if (!keys.includes(m.cache)) {
      setStatus({ state: "off", key: "v52o.st_off" });
      doc.documentElement.dataset.offlineState = "off";
      return { saved: 0, total: m.files.length };
    }
    const cache = await win.caches.open(m.cache);
    const base = new URL(MANIFEST_URL, win.location.href);
    let saved = 0;
    for (const f of m.files) if (await cache.match(new URL(f, base).href, { ignoreSearch: true })) saved += 1;
    let bundleSha = "";
    const b = await cache.match(new URL(m.bundle, base).href);
    if (b && win.crypto && win.crypto.subtle) bundleSha = hex(await win.crypto.subtle.digest("SHA-256", await b.arrayBuffer()));
    const s = readinessSummary({ saved, total: m.files.length, bundleSha });
    setStatus(s);
    doc.documentElement.dataset.offlineState = s.state;
    doc.documentElement.dataset.offlineSaved = `${saved}/${m.files.length}`;
    return { saved, total: m.files.length, bundleSha };
  }

  async function enable() {
    if (!supported) return check();
    setStatus({ state: "working", key: "v52o.st_working" });
    await win.navigator.serviceWorker.register(SW_URL, { scope: "./" });
    await win.navigator.serviceWorker.ready;
    return check();
  }

  async function remove() {
    if (!supported) return check();
    const regs = await win.navigator.serviceWorker.getRegistrations();
    const scope = new URL("./", win.location.href).href;
    for (const r of regs) if (r.scope === scope) await r.unregister();
    // Item 418 N-2: never fetch the manifest here, so a second tap while offline still removes cleanly.
    for (const k of await win.caches.keys()) if (isV52Cache(k)) await win.caches.delete(k);
    setStatus({ state: "off", key: "v52o.st_removed" });
    doc.documentElement.dataset.offlineState = "removed";
    return true;
  }

  const guard = (fn) => () => fn().catch(() => setStatus({ state: "partial", key: "v52o.st_partial", vars: { saved: 0, total: 0 } }));
  $("offline-enable").addEventListener("click", guard(enable));
  $("offline-check").addEventListener("click", guard(check));
  $("offline-remove").addEventListener("click", guard(remove));
  win.__furgoodOffline = { enable, check, remove };

  applyDom();
  doc.documentElement.dataset.offlineReady = "1";
}

if (typeof document !== "undefined" && typeof window !== "undefined" && document.getElementById("offline-enable")) {
  boot(document, window);
}
