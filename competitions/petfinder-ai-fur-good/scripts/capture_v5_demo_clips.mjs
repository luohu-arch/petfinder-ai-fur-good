#!/usr/bin/env node
/**
 * Local browser capture helper for the v5 demo video (8 shots of
 * docs/video/narration_script_v5.json, SHA-256 6bfff526eccd...).
 *
 * Serves competitions/petfinder-ai-fur-good/web/ on 127.0.0.1 only, drives a local
 * headless Chrome over the DevTools Protocol (Node's built-in WebSocket, zero npm
 * deps), blocks every non-loopback request, performs each shot's scripted UI actions
 * while grabbing frames, and encodes `shot_01.mp4 .. shot_08.mp4` (1920x1080, 30 fps,
 * exact shot length) with local ffmpeg. Feed the folder to the video studio kit:
 *
 *   python3 -B assemble_demo_video.py --clips-dir <out-dir>
 *
 * Usage:
 *   node scripts/capture_v5_demo_clips.mjs --plan                 # print the shot plan (no browser)
 *   node scripts/capture_v5_demo_clips.mjs --out <dir> [--chrome <path>] [--photo <jpg>] [--fps 10]
 *
 * Privacy: no uploads, no network beyond 127.0.0.1, no real listings (synthetic sample only).
 */
import { createHash } from "node:crypto";
import { spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { tr } from "../web/v5/i18n_v5_app.js";

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const COMP_DIR = path.resolve(HERE, "..");
export const WEB_DIR = path.join(COMP_DIR, "web");
export const NARRATION_PATH = path.join(COMP_DIR, "docs", "video", "narration_script_v5.json");
export const NARRATION_SHA256 = "6bfff526eccd886c552b376842e37d691052242b41d33ca0b1dd636ec9615018";
export const VIEWPORT = Object.freeze({ width: 1920, height: 1080 });

/** Per-shot UI script: [tab, steps]; each step = [atSecond, js expression run in the page]. */
export const SHOT_ACTIONS = Object.freeze({
  1: { tab: "listing", steps: [[0, "window.scrollTo(0,0)"]] },
  2: {
    tab: "listing",
    steps: [
      [1, "document.getElementById('lang-en').click()"],
      [3.5, "document.getElementById('lang-bm').click()"],
      [6.5, "document.getElementById('lang-zh').click()"],
      [9.5, "document.getElementById('lang-en').click()"],
    ],
  },
  3: { tab: "studio", steps: [[0.5, "window.__furgoodLoadPhoto && window.__furgoodLoadPhoto()"]] },
  4: {
    tab: "studio",
    pre: "photo",
    steps: [
      [1, "document.getElementById('enhance-btn').click()"],
      ...[3, 4, 5, 6, 7, 8, 9, 10].map((s, i) => [s, `(()=>{const r=document.getElementById('split');r.value=${10 + i * 11};r.dispatchEvent(new Event('input'))})()`]),
      [12, "document.querySelector('[data-crop=\"4:5\"]').click()"],
    ],
  },
  5: {
    tab: "listing",
    steps: [
      [1, "document.getElementById('sample-listing').click()"],
      [8, "document.getElementById('listing-result').scrollIntoView({behavior:'smooth'})"],
    ],
  },
  6: {
    tab: "studio",
    pre: "photo+enhance",
    steps: [
      [1, "document.getElementById('render-posters').click()"],
      [4, "document.getElementById('poster-grid').scrollIntoView({behavior:'smooth'})"],
      [14, "(()=>{const s=document.getElementById('poster-variant');s.value='rm_sponsorship';document.getElementById('render-posters').click()})()"],
    ],
  },
  7: {
    tab: "impact",
    steps: [
      [2, "document.querySelector('#campaign-list button') && document.querySelector('#campaign-list button').click()"],
      [8, "document.getElementById('campaign-list').scrollIntoView({behavior:'smooth'})"],
    ],
  },
  8: {
    tab: "batch",
    steps: [
      [1, "document.getElementById('batch-sample').click()"],
      [6, "document.getElementById('bench-run').click()"],
      [9, "document.querySelector('.bench').scrollIntoView({behavior:'smooth'})"],
    ],
  },
});

export function sha256(buf) {
  return createHash("sha256").update(buf).digest("hex");
}

/**
 * Off-camera preconditions re-established after each shot's Page.navigate (which resets in-memory state):
 * "photo" loads --photo and waits for #enhance-btn to enable; "photo+enhance" additionally enhances it.
 */
export const PRECONDITIONS = Object.freeze({
  photo: Object.freeze(["load_photo", "await_enhance_enabled"]),
  "photo+enhance": Object.freeze(["load_photo", "await_enhance_enabled", "click_enhance", "await_enhance_done"]),
});
const PRE_JS = Object.freeze({
  load_photo: "window.__furgoodLoadPhoto ? window.__furgoodLoadPhoto().then(() => true) : false",
  await_enhance_enabled: "!document.getElementById('enhance-btn').disabled",
  click_enhance: "(document.getElementById('enhance-btn').click(), true)",
  await_enhance_done: `(() => { const s = document.getElementById('enhance-status').textContent; return s !== '' && s !== ${JSON.stringify(tr("en", "enhance.working"))}; })()`,
});

/** Load + verify the sealed narration and align it with SHOT_ACTIONS. */
export function loadPlan(narrationPath = NARRATION_PATH) {
  const raw = fs.readFileSync(narrationPath);
  const digest = sha256(raw);
  if (digest !== NARRATION_SHA256) throw new Error(`narration sha256 mismatch: ${digest}`);
  const doc = JSON.parse(raw.toString("utf8"));
  const shots = doc.shots.map((s) => {
    const action = SHOT_ACTIONS[s.id];
    if (!action) throw new Error(`no capture action for shot ${s.id}`);
    for (const [at] of action.steps) if (!(at >= 0 && at < s.seconds)) throw new Error(`shot ${s.id} step at ${at}s outside ${s.seconds}s`);
    return { id: s.id, title: s.title, seconds: s.seconds, start_s: s.start_s, end_s: s.end_s, tab: action.tab, steps: action.steps.length, file: `shot_${String(s.id).padStart(2, "0")}.mp4` };
  });
  return { runtime_seconds: doc.runtime_seconds, total: shots.reduce((a, s) => a + s.seconds, 0), shots };
}

const MIME = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json", ".png": "image/png", ".jpg": "image/jpeg" };

/** Loopback-only static server rooted at web/ (path traversal refused). */
export function startServer(root = WEB_DIR, extra = {}) {
  const base = path.resolve(root);
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, "http://127.0.0.1");
    if (extra[url.pathname]) {
      res.writeHead(200, { "content-type": extra[url.pathname].type });
      res.end(extra[url.pathname].body);
      return;
    }
    let pathname;
    try {
      pathname = decodeURIComponent(url.pathname);
    } catch (_) {
      res.writeHead(400);
      res.end();
      return;
    }
    const p = path.resolve(base, "." + pathname.replace(/\/$/, "/index.html"));
    if (!p.startsWith(base + path.sep) || !fs.existsSync(p) || !fs.statSync(p).isFile()) {
      res.writeHead(404);
      res.end();
      return;
    }
    res.writeHead(200, { "content-type": MIME[path.extname(p)] || "application/octet-stream" });
    fs.createReadStream(p).pipe(res);
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve({ server, port: server.address().port })));
}

function findChrome(explicit) {
  const candidates = [explicit, process.env.CHROME_PATH, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/usr/bin/google-chrome", "/usr/bin/chromium"];
  return candidates.find((c) => c && fs.existsSync(c));
}

async function cdpConnect(port) {
  for (let i = 0; i < 100; i += 1) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const page = list.find((x) => x.type === "page");
      if (page) return page.webSocketDebuggerUrl;
    } catch (_) {}
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("Chrome DevTools endpoint not reachable");
}

function cdpClient(wsUrl) {
  const ws = new WebSocket(wsUrl);
  let id = 0;
  const pending = new Map();
  const handlers = new Map();
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result);
    } else if (msg.method && handlers.has(msg.method)) handlers.get(msg.method)(msg.params);
  };
  return new Promise((resolve) => {
    ws.onopen = () =>
      resolve({
        send: (method, params = {}) =>
          new Promise((res, rej) => {
            id += 1;
            pending.set(id, { resolve: res, reject: rej });
            ws.send(JSON.stringify({ id, method, params }));
          }),
        on: (method, fn) => handlers.set(method, fn),
        close: () => ws.close(),
      });
  });
}

function encodeShot(framesDir, fps, seconds, outFile) {
  return new Promise((resolve, reject) => {
    const args = ["-y", "-loglevel", "error", "-framerate", String(fps), "-i", path.join(framesDir, "f_%05d.jpg"),
      "-vf", `scale=${VIEWPORT.width}:${VIEWPORT.height}:force_original_aspect_ratio=decrease,pad=${VIEWPORT.width}:${VIEWPORT.height}:(ow-iw)/2:(oh-ih)/2:color=white,fps=30,tpad=stop_mode=clone:stop_duration=${seconds}`,
      "-t", String(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-preset", "medium", "-crf", "18", "-an", "-movflags", "+faststart", outFile];
    const p = spawn("ffmpeg", args, { stdio: "inherit" });
    p.on("exit", (code) => (code === 0 ? resolve() : reject(new Error(`ffmpeg exit ${code}`))));
  });
}

async function capture({ out, chrome, photo, fps }) {
  const plan = loadPlan();
  const chromePath = findChrome(chrome);
  if (!chromePath) throw new Error("local Chrome not found; pass --chrome <path>");
  fs.mkdirSync(out, { recursive: true });
  const extra = {};
  if (photo) extra["/__demo_photo.jpg"] = { type: "image/jpeg", body: fs.readFileSync(photo) };
  const { server, port } = await startServer(WEB_DIR, extra);
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "furgood-cap-"));
  const debugPort = 9300 + Math.floor(Math.random() * 500);
  const proc = spawn(chromePath, [
    "--headless=new", `--remote-debugging-port=${debugPort}`, `--user-data-dir=${profile}`, `--window-size=${VIEWPORT.width},${VIEWPORT.height}`,
    "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--disable-sync", "--disable-component-update",
    "--disable-domain-reliability", "--disable-client-side-phishing-detection", "--metrics-recording-only", "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1",
    "about:blank",
  ], { stdio: "ignore" });
  try {
    const cdp = await cdpClient(await cdpConnect(debugPort));
    await cdp.send("Fetch.enable", { patterns: [{ urlPattern: "*" }] });
    const origin = `http://127.0.0.1:${port}`;
    cdp.on("Fetch.requestPaused", (p) => {
      const ok = p.request.url.startsWith(`${origin}/`) || /^(data|blob):/.test(p.request.url);
      cdp.send(ok ? "Fetch.continueRequest" : "Fetch.failRequest", ok ? { requestId: p.requestId } : { requestId: p.requestId, errorReason: "BlockedByClient" }).catch(() => {});
    });
    await cdp.send("Emulation.setDeviceMetricsOverride", { width: VIEWPORT.width, height: VIEWPORT.height, deviceScaleFactor: 1, mobile: false });
    await cdp.send("Page.enable");
    const evalJs = async (expression) => (await cdp.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result.value;
    async function runPre(name) {
      const js = PRE_JS[name];
      if (!name.startsWith("await_")) return evalJs(js);
      for (let i = 0; i < 300; i += 1) {
        if (await evalJs(js)) return true;
        await new Promise((r) => setTimeout(r, 100));
      }
      throw new Error(`precondition timed out: ${name}`);
    }
    const loaderJs = photo
      ? `window.__furgoodLoadPhoto=async()=>{const b=await (await fetch('/__demo_photo.jpg')).blob();const f=new File([b],'demo.jpg',{type:'image/jpeg'});const i=document.getElementById('photo-input');const dt=new DataTransfer();dt.items.add(f);i.files=dt.files;i.dispatchEvent(new Event('change'))}`
      : "";
    for (const shot of plan.shots) {
      const action = SHOT_ACTIONS[shot.id];
      await cdp.send("Page.navigate", { url: `${origin}/v5/index.html?lang=en&tab=${action.tab}` });
      await new Promise((r) => setTimeout(r, 1500));
      if (loaderJs) {
        await cdp.send("Runtime.evaluate", { expression: loaderJs });
        if (action.pre) {
          for (const step of PRECONDITIONS[action.pre]) {
            if (step === "click_enhance") await evalJs("document.getElementById('enhance-status').textContent = ''; true");
            await runPre(step);
          }
        }
      }
      const framesDir = fs.mkdtempSync(path.join(os.tmpdir(), `furgood-shot${shot.id}-`));
      const total = Math.round(shot.seconds * fps);
      const t0 = Date.now();
      let next = 0;
      for (let k = 0; k < total; k += 1) {
        const at = k / fps;
        while (next < action.steps.length && action.steps[next][0] <= at) {
          await cdp.send("Runtime.evaluate", { expression: action.steps[next][1], awaitPromise: true }).catch(() => {});
          next += 1;
        }
        const { data } = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 90 });
        fs.writeFileSync(path.join(framesDir, `f_${String(k).padStart(5, "0")}.jpg`), Buffer.from(data, "base64"));
        const wait = t0 + ((k + 1) * 1000) / fps - Date.now();
        if (wait > 0) await new Promise((r) => setTimeout(r, wait));
      }
      await encodeShot(framesDir, fps, shot.seconds, path.join(out, shot.file));
      fs.rmSync(framesDir, { recursive: true, force: true });
      process.stdout.write(`${shot.file} ${shot.seconds}s ${shot.title}\n`);
    }
    cdp.close();
  } finally {
    await new Promise((resolve) => {
      proc.once("exit", resolve);
      proc.kill("SIGTERM");
      setTimeout(resolve, 5000);
    });
    server.close();
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  }
}

function parseArgs(argv) {
  const a = { fps: 10 };
  for (let i = 0; i < argv.length; i += 1) {
    const k = argv[i];
    if (k === "--plan") a.plan = true;
    else if (k === "--out") a.out = argv[++i];
    else if (k === "--chrome") a.chrome = argv[++i];
    else if (k === "--photo") a.photo = argv[++i];
    else if (k === "--fps") a.fps = Number(argv[++i]);
    else throw new Error(`unknown argument ${k}`);
  }
  return a;
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  const args = parseArgs(process.argv.slice(2));
  if (args.plan || !args.out) {
    console.log(JSON.stringify(loadPlan(), null, 2));
  } else {
    capture(args).catch((e) => {
      console.error(String((e && e.message) || e));
      process.exit(1);
    });
  }
}
