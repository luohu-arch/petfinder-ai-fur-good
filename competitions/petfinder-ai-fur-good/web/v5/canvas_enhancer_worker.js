// canvas_enhancer_worker.js — same-origin module Worker for the v5 photo enhancer.
// Load with: new Worker("canvas_enhancer_worker.js", { type: "module" }) — never from a blob: URL.
// No DOM, no network: receives a transferable RGBA buffer, returns the enhanced buffer.
// Academic competition entry (luohu-arch/petfinder-ai-fur-good). MIT.

import { enhance, smartCrop, validateImageBuffer, blendStrength } from "./canvas_enhancer.js";

/**
 * Pure message handler (unit-testable in Node).
 * in : { id, op: "enhance"|"crop"|"blend", width, height, buffer: ArrayBuffer, opts?, enhancedBuffer?, strength?, preset? }
 * out: { id, ok, op, width, height, buffer?, enhancedBuffer?, report?, crop?, error? } + transfer list
 */
export function handleMessage(msg) {
  const id = msg && msg.id;
  try {
    if (!msg || typeof msg !== "object") throw new TypeError("message must be an object");
    const { op = "enhance", width, height, buffer } = msg;
    if (!(buffer instanceof ArrayBuffer)) throw new TypeError("buffer must be a transferable ArrayBuffer");
    const img = { width, height, data: new Uint8ClampedArray(buffer) };
    validateImageBuffer(img); // 16.7 MP cap, fail-closed before any extra allocation
    if (op === "enhance") {
      const r = enhance(img, msg.opts || {});
      const out = r.image.data.buffer;
      const enh = r.enhanced.data.buffer;
      return { reply: { id, ok: true, op, width, height, buffer: out, enhancedBuffer: enh, report: r.report }, transfer: [out, enh] };
    }
    if (op === "crop") {
      return { reply: { id, ok: true, op, width, height, crop: smartCrop(img, msg.preset || "1:1") }, transfer: [] };
    }
    if (op === "blend") {
      if (!(msg.enhancedBuffer instanceof ArrayBuffer)) throw new TypeError("enhancedBuffer required");
      const enh = { width, height, data: new Uint8ClampedArray(msg.enhancedBuffer) };
      validateImageBuffer(enh);
      const out = blendStrength(img, enh, msg.strength).data.buffer;
      return { reply: { id, ok: true, op, width, height, buffer: out }, transfer: [out] };
    }
    throw new Error(`unknown op ${String(op)}`);
  } catch (e) {
    return { reply: { id, ok: false, error: String((e && e.message) || e) }, transfer: [] };
  }
}

// Wire up only when actually running inside a dedicated Worker (not in Node tests / main thread).
const scope = typeof self !== "undefined" ? self : null;
const inWorker =
  !!scope &&
  typeof WorkerGlobalScope !== "undefined" &&
  scope instanceof WorkerGlobalScope && // eslint-disable-line no-undef
  typeof scope.postMessage === "function";
if (inWorker) {
  scope.onmessage = (ev) => {
    const { reply, transfer } = handleMessage(ev.data);
    scope.postMessage(reply, transfer);
  };
}
