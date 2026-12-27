#!/usr/bin/env node
// Draws the film: render.mjs [FOLDER] [--cache=FOLDER] [--apple | --preview | --video [--dark]]. film.sh calls it.
// - `--video` draws a film.mp4 of 1920 by 1080 for places that take no AVIF. It does not loop: it starts with the first words and ends on the logo.
// - `--apple` draws film-apple{,-dark}.avif for Safari. For every picture, Apple starts again from the last complete one, so a film with few of them
//   plays at about 5 pictures a second. This one has a complete picture every 10, is narrower, and still weighs about twice as much.
// - Several browsers each draw a run of frames in order, at the size of the film. Pictures go to ffmpeg through memory, not files.
// - A drawing in four stand-in colours gives the light and the dark film at once (shm_unpack.c). Scenes with other colours (flags, or anything marked `data-colors`) are drawn twice.
// - A picture that does not change is stored once, with a longer duration (mp4_vfr.mjs).
// - With a cache, only the scenes that changed are drawn again.
import { execFileSync, spawn } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import readline from "node:readline";
import { createRequire } from "node:module";
import { patchMp4VfrDurations } from "./mp4_vfr.mjs";

const tTotal0 = performance.now();

const SCRIPT_DIR = path.dirname(new URL(import.meta.url).pathname);
const FILM_DIR = process.env.FAZAN_FILM_DIR || SCRIPT_DIR;
const require = createRequire(path.join(FILM_DIR, "package.json"));
// Resolve esbuild bundled inside pnpm store (already installed as a Remotion transitive dep)
const esbuildPath = fs.readdirSync(path.join(FILM_DIR, "node_modules/.pnpm")).find((d) => d.startsWith("esbuild@"));
const esbuild = require(path.join(FILM_DIR, "node_modules/.pnpm", esbuildPath, "node_modules/esbuild"));
const FONT_DIR = path.resolve(FILM_DIR, "../font");
const LOGO_SVG = fs.readFileSync(path.resolve(FILM_DIR, "../../assets/logo.svg"), "utf8");
const CHROME_BIN =
  process.env.CHROME_BIN ||
  (() => {
    const base = path.join(FILM_DIR, "node_modules/.remotion/chrome-headless-shell");
    const ver = fs.readdirSync(base)[0];
    return path.join(base, ver, "linux64/chrome-headless-shell-linux64/chrome-headless-shell");
  })();
const UNPACK_BIN = path.join(FILM_DIR, "out/shm_unpack"); // built from shm_unpack.c

const args = process.argv.slice(2);
const OUT_DIR = path.resolve(args.find((a) => !a.startsWith("--")) || path.resolve(FILM_DIR, "../../assets"));
const VIDEO = args.includes("--video");
const PREVIEW = VIDEO || args.includes("--preview"); // both are one theme, as an MP4
const APPLE = !PREVIEW && args.includes("--apple");
const PREVIEW_DARK = args.includes("--dark");
const MP4_NAME = `${VIDEO ? "film" : "preview"}${PREVIEW_DARK ? "-dark" : ""}.mp4`;
const cacheArg = args.find((a) => a.startsWith("--cache="));
const CACHE_DIR = cacheArg ? cacheArg.slice("--cache=".length) : null;

const CRF = process.env.AVIF_CRF || "35";
const CPU_USED = process.env.AVIF_CPU_USED || "6";
const LAG = process.env.AVIF_LAG || "19";
const AOM_PARAMS = process.env.AVIF_AOM_PARAMS ?? "enable-cdef=0:enable-restoration=0";
// Memory-safe defaults (~2.5-3 GB peak RAM on 16 threads, <= 1.16 MB/theme, ~37s cold / ~11s cached edit):
const WORKERS = Number(process.env.WORKERS || 6);
const MAX_CHUNK = Number(process.env.MAX_CHUNK || 170);
const ENC_THREADS = Number(process.env.ENC_THREADS || 3);

const W = VIDEO ? 1920 : 1680;
const H = VIDEO ? 1080 : 900;
const FPS = 60;
const APPLE_ARGS = ["-vf", "scale=1232:660:flags=lanczos:in_range=pc:out_range=pc", "-g", "10", "-keyint_min", "10"]; // the same shape as 1680 by 900
const ENC_SIG = `v3_cu${CPU_USED}_crf${CRF}_lag${LAG}_${AOM_PARAMS}${APPLE ? APPLE_ARGS.join("_") : ""}`;

fs.mkdirSync(OUT_DIR, { recursive: true });
if (CACHE_DIR) fs.mkdirSync(CACHE_DIR, { recursive: true });
const WORK_DIR = fs.mkdtempSync(path.join(FILM_DIR, "out/work-"));

// Ensure shm_unpack helper is compiled
execFileSync("gcc", ["-O3", "-march=native", "-o", UNPACK_BIN, path.join(FILM_DIR, "shm_unpack.c")]);

// --- Stage 1: Fast esbuild bundle of Film.tsx ---
const tBundle0 = performance.now();
const bundleDir = `${WORK_DIR}/bundle`;
fs.mkdirSync(bundleDir, { recursive: true });

const remotionShim = `
import { Easing, interpolate, AbsoluteFill } from "${FILM_DIR}/node_modules/remotion/dist/esm/index.mjs";
import React, { createContext, useContext } from "react";
export { Easing, interpolate, AbsoluteFill };
export const FrameCtx = createContext(0);
export const useCurrentFrame = () => useContext(FrameCtx);
export const useVideoConfig = () => ({ width: ${W}, height: ${H}, fps: ${FPS}, id: "Film", defaultProps: {} });
export const staticFile = (p) => "/public/" + p.replace(/^\\/+/, "");
export const Img = ({ src, style, ...rest }) => React.createElement("img", { src, style, ...rest });
export const delayRender = () => 1;
export const continueRender = () => {};
export const cancelRender = (e) => { throw e; };
`;

const entrySrc = `
import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { FrameCtx } from "remotion";
import { DARK, Film, LIGHT, STILL, T } from "${FILM_DIR}/src/${process.env.FILM || "Film"}.tsx";
import { FLAGS } from "${FILM_DIR}/src/places.ts";
// Stand-ins that keep the four colours apart, so that one drawing gives both the light and the dark film.
const PACK = { ground: "#000000", ink: "#FF0000", soft: "#00FF00", red: "#0000FF" };

let setSt = null;
function App({ logo }) {
  const [s, _set] = useState({ frame: 0, dark: false, pack: false });
  setSt = _set;
  const film = React.createElement(Film, { dark: s.dark, logo, colors: s.pack ? PACK : undefined, tall: ${VIDEO} });
  // A video is a little taller than the film: 1680 by 945, drawn 8/7 as large. The film shows what lies above and below it.
  const page = ${VIDEO} ? React.createElement("section", { style: { position: "absolute", inset: 0, background: (s.dark ? DARK : LIGHT).ground } }, React.createElement("section", { style: { position: "absolute", left: 0, top: 22.75, width: 1680, height: 900, zoom: 8 / 7 } }, film)) : film;
  return s.frame < 0 ? null : React.createElement(FrameCtx.Provider, { value: s.frame }, page);
}
window.__DURATION = Math.round(T.end * ${FPS});
window.__mount = async (logo) => {
  const st = document.createElement("style");
  st.textContent = "#root div { will-change: transform; }";
  document.head.appendChild(st);
  await Promise.all(FLAGS.map(src => new Promise(res => {
    const i = new Image(); i.onload = i.onerror = res; i.src = src;
  })));
  const root = createRoot(document.getElementById("root"));
  flushSync(() => root.render(React.createElement(App, { logo })));
  await document.fonts.ready;
  return { duration: window.__DURATION, still: Math.round(STILL * ${FPS}), again: T.again, close: T.close, colors: [LIGHT, DARK].flatMap((c) => [c.ground, c.ink, c.soft, c.red]).join(" ") };
};
window.__set = (frame, dark, pack) => {
  flushSync(() => setSt({ frame, dark, pack }));
};
window.__scanAll = () => {
  const total = window.__DURATION;
  const unique = []; // [frame, ticks, hasImg, print, births]
  const born = new Map(); // when each element that is on the page came in
  let prev = null;
  // A number that stands for a page: all pages at once are too much for one message. Two of 53 bits (cyrb53, public domain).
  const print = (s) => [1, 2].map((seed) => {
    let a = 0xdeadbeef ^ seed, b = 0x41c6ce57 ^ seed;
    for (let i = 0; i < s.length; i++) { const c = s.charCodeAt(i); a = Math.imul(a ^ c, 2654435761); b = Math.imul(b ^ c, 1597334677); }
    a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
    b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
    return 4294967296 * (2097151 & b) + (a >>> 0);
  }).join("-");
  // A hundredth of a pixel does not show, but a hundredth of a size does: that is several pixels at the end of a line.
  const norm = (s) => s.replace(/(scale\\()?(\\d+\\.\\d{3,})/g, (_, size = "", n) => size + Number(n).toFixed(size ? 4 : 2));
  for (let f = 0; f < total; f++) {
    flushSync(() => setSt({ frame: f, dark: false, pack: false }));
    const root = document.getElementById("root");
    const html = norm(root.innerHTML);
    const here = [...root.querySelectorAll("div")];
    for (const e of here) if (!born.has(e)) born.set(e, f);
    if (html === prev) {
      unique[unique.length - 1][1]++;
    } else {
      const hasImg = root.querySelector("img, [data-colors]") !== null;
      unique.push([f, 1, hasImg, print(html), [...new Set(here.map((e) => born.get(e)))].flatMap((b) => [b, b + 1]).filter((b, i, all) => b < f && all.indexOf(b) === i).sort((a, b) => a - b)]);
      prev = html;
    }
  }
  return { total, unique };
};
`;

await esbuild.build({
  stdin: { contents: entrySrc, resolveDir: FILM_DIR, loader: "tsx" },
  nodePaths: [`${FILM_DIR}/node_modules`],
  bundle: true,
  format: "esm",
  jsx: "automatic",
  minify: true,
  define: { "process.env.NODE_ENV": '"production"' },
  target: "es2022",
  outfile: `${bundleDir}/app.js`,
  loader: { ".svg": "dataurl" },
  plugins: [
    {
      name: "shim",
      setup(b) {
        b.onResolve({ filter: /^remotion$/ }, () => ({ path: "shim", namespace: "s" }));
        b.onLoad({ filter: /.*/, namespace: "s" }, () => ({
          contents: remotionShim,
          resolveDir: FILM_DIR,
          loader: "js",
        }));
      },
    },
  ],
});
fs.writeFileSync(
  `${bundleDir}/index.html`,
  `<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;padding:0;width:${W}px;height:${H}px;overflow:hidden}*{box-sizing:border-box}#root{position:relative;width:${W}px;height:${H}px;overflow:hidden}</style></head><body><div id="root"></div><script type="module" src="/app.js"></script></body></html>`
);
const bundleMs = performance.now() - tBundle0;

// The page can ask for these and nothing else: no path from a request reaches the disk.
const FILES = new Map([
  ["/index.html", ["text/html", fs.readFileSync(`${bundleDir}/index.html`)]],
  ["/app.js", ["application/javascript", fs.readFileSync(`${bundleDir}/app.js`)]],
  ["/logo.svg", ["image/svg+xml", LOGO_SVG]],
  ...fs.readdirSync(FONT_DIR).filter((f) => f.endsWith(".ttf")).map((f) => [`/public/${f}`, ["font/ttf", fs.readFileSync(path.join(FONT_DIR, f))]]),
]);
const server = http.createServer((req, res) => {
  const [type, body] = FILES.get(req.url) ?? [];
  res.writeHead(body ? 200 : 404, type && { "Content-Type": type });
  res.end(body);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const port = server.address().port;

async function openWorker(idx) {
  const udir = `${WORK_DIR}/chrome_${idx}`;
  const chrome = spawn(CHROME_BIN, [
    "--headless=old",
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--single-process",
    "--no-zygote",
    "--disable-gpu",
    "--num-raster-threads=1",
    "--font-render-hinting=none",
    "--hide-scrollbars",
    "--remotion-shared-memory-capture",
    "--force-device-scale-factor=1",
    "--remote-debugging-port=0",
    `--user-data-dir=${udir}`,
    "about:blank",
  ], { stdio: ["ignore", "ignore", "pipe"] });

  const wsUrl = await new Promise((resolve, reject) => {
    let b = "";
    chrome.stderr.on("data", (d) => {
      b += d;
      const m = b.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m) resolve(m[1]);
    });
    chrome.on("exit", (c) => reject(new Error(`Chrome ${idx} exit ${c}: ${b.slice(-300)}`)));
  });
  const targets = await (await fetch(wsUrl.replace(/^ws:/, "http:").replace(/\/devtools\/browser\/.*/, "/json/list"))).json();
  const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r));
  let id = 0;
  const pend = new Map();
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data);
    if (m.id && pend.has(m.id)) {
      const { res, rej } = pend.get(m.id);
      pend.delete(m.id);
      if (m.error) rej(new Error(JSON.stringify(m.error)));
      else res(m.result);
    }
  });
  let closed = false;
  ws.addEventListener("close", ({ code }) => {
    closed = true;
    for (const { rej } of pend.values()) rej(new Error(`Chrome ${idx} closed the connection (${code})`));
  });
  const send = (method, params = {}) =>
    new Promise((res, rej) => {
      if (closed) return rej(new Error(`Chrome ${idx} is gone`));
      const c = ++id;
      pend.set(c, { res, rej });
      ws.send(JSON.stringify({ id: c, method, params }));
    });

  await send("Page.enable");
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: W, height: H, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/index.html` });
  await new Promise((r) => setTimeout(r, 100));
  const mres = await send("Runtime.evaluate", {
    expression: `(async()=>{ while(typeof window.__mount!=="function") await new Promise(r=>setTimeout(r,5)); return await window.__mount(await (await fetch("/logo.svg")).text()); })()`,
    awaitPromise: true,
    returnByValue: true,
  });

  if (mres.exceptionDetails) throw new Error(JSON.stringify(mres.exceptionDetails));
  const slotCap = W * H * 4 + 4096;
  const pool = await send("Page.remotionCreateFramePool", { slotCount: 2, slotCapacity: slotCap });
  const shmPath = "/dev/shm" + pool.sharedMemoryName;

  const unpack = spawn(UNPACK_BIN, [], { stdio: ["pipe", "pipe", "inherit"] });
  const rl = readline.createInterface({ input: unpack.stdout });
  const waiters = [];
  rl.on("line", (line) => {
    const w = waiters.shift();
    if (w) w(line);
  });
  const uCmd = (cmd) =>
    new Promise((res) => {
      waiters.push(res);
      unpack.stdin.write(cmd + "\n");
    });
  await uCmd(`OPEN_SHM ${shmPath} ${slotCap} ${W} ${H} ${mres.result.value.colors}`);

  let fid = 1;
  async function captureFrame(mode, still1 = "-", still2 = "-") {
    const f = String(fid++);
    await send("Page.captureScreenshot", {
      format: "png",
      clip: { x: 0, y: 0, width: W, height: H, scale: 1 },
      captureBeyondViewport: true,
      optimizeForSpeed: true,
      fromSurface: true,
      remotionFrameSlot: 0,
      remotionFrameId: f,
      remotionFastViewport: true,
    });
    const status = await uCmd(`FRAME 0 ${mode} ${still1} ${still2}`);
    await send("Page.remotionReleaseFrame", { slot: 0, frameId: f });
    return status;
  }

  async function close() {
    unpack.stdin.write("QUIT\n");
    unpack.stdin.end();
    try { await send("Page.remotionDestroyFramePool"); } catch {}
    ws.close();
    chrome.kill();
  }
  return { send, uCmd, captureFrame, close, film: mres.result.value };
}

// Boot Chrome workers and scan all frames in worker 0
const tBoot0 = performance.now();
const workers = await Promise.all(Array.from({ length: WORKERS }, (_, i) => openWorker(i)));
const { still, colors: COLORS, again: AGAIN, close: CLOSE } = workers[0].film;
const STILL_FRAME = APPLE ? -1 : still; // the other run writes the stills
const scanRes = await workers[0].send("Runtime.evaluate", {
  expression: `window.__scanAll()`,
  returnByValue: true,
});
const { total: totalFrames, unique } = scanRes.result.value;
const bootScanMs = performance.now() - tBoot0;

// Partition into contiguous packable vs native-img segments, split at settled still frames (ticks >= 6)
const rawSegments = [];
let segStart = 0;
for (let i = 1; i <= unique.length; i++) {
  if (i === unique.length || unique[i][2] !== unique[segStart][2]) {
    rawSegments.push({ pack: !unique[segStart][2], items: unique.slice(segStart, i) });
    segStart = i;
  }
}

const chunks = [];
for (const seg of rawSegments) {
  const items = seg.items;
  if (items.length <= MAX_CHUNK + 20) {
    chunks.push({ pack: seg.pack, items });
    continue;
  }
  const nSub = Math.max(2, Math.ceil(items.length / MAX_CHUNK));
  const cuts = [0];
  for (let s = 1; s < nSub; s++) {
    const ideal = Math.round((s * items.length) / nSub);
    let best = ideal, bestDist = Infinity;
    {
      for (let i = Math.max(cuts[cuts.length - 1] + 20, ideal - 65); i < Math.min(items.length - 20, ideal + 65); i++) {
        if (items[i][1] >= 6) {
          const d = Math.abs(i - ideal);
          if (d < bestDist) { bestDist = d; best = i; }
        }
      }
    }
    if (best > cuts[cuts.length - 1]) cuts.push(best);
  }
  cuts.push(items.length);
  for (let k = 0; k < cuts.length - 1; k++) {
    chunks.push({ pack: seg.pack, items: items.slice(cuts[k], cuts[k + 1]) });
  }
}

// Compute content hash for each chunk (used for incremental chunk cache!)
const fontHash = crypto.createHash("sha256").update(fs.readFileSync(path.join(FONT_DIR, "Besley.ttf"))).digest("hex").slice(0, 8);
for (const ch of chunks) {
  const h = crypto.createHash("sha256");
  h.update(`${ENC_SIG}|${fontHash}|${COLORS}|${STILL_FRAME}|`);
  for (const [, cnt, , print] of ch.items) {
    h.update(String(cnt) + ":" + print + "\n");
  }
  ch.hash = h.digest("hex").slice(0, 16);
  ch.births = ch.items[0][4];
  ch.items = ch.items.map(([f, cnt]) => [f, cnt]);
}

function spawnFfmpegAv1(fifoPath, mp4Raw, threads) {
  // CRITICAL: -color_range pc -colorspace bt709 BEFORE -i tells ffmpeg the raw yuv444p input is ALREADY full-range BT.709!
  const ffArgs = [
    "-loglevel", "error", "-y",
    "-f", "rawvideo", "-pix_fmt", "yuv444p", "-s", `${W}x${H}`, "-framerate", String(FPS),
    "-color_range", "pc", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "iec61966-2-1",
    "-i", fifoPath,
    "-video_track_timescale", String(FPS),
    "-color_range", "pc", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "iec61966-2-1",
    ...(APPLE ? APPLE_ARGS : []),
    "-c:v", "libaom-av1", "-crf", String(CRF), "-cpu-used", String(CPU_USED),
    "-lag-in-frames", String(LAG),
    "-row-mt", "1", "-tiles", "2x2", "-threads", String(threads),
    ...(AOM_PARAMS ? ["-aom-params", AOM_PARAMS] : []),
    mp4Raw,
  ];
  const ff = spawn("ffmpeg", ffArgs, { stdio: ["ignore", "ignore", "pipe"] });
  let err = "";
  ff.stderr.on("data", (d) => (err += d));
  const done = new Promise((res, rej) =>
    ff.on("close", (c) => (c === 0 ? res() : rej(new Error(`ffmpeg ${mp4Raw} fail ${c}: ${err}`))))
  );
  return { ff, done };
}

function spawnFfmpegPreview(fifoPath, mp4Raw) {
  const ffArgs = [
    "-loglevel", "error", "-y",
    "-f", "rawvideo", "-pix_fmt", "yuv444p", "-s", `${W}x${H}`, "-framerate", String(FPS),
    "-color_range", "pc", "-colorspace", "bt709",
    "-i", fifoPath,
    ...(VIDEO ? ["-color_range", "pc", "-colorspace", "bt709"] : ["-vf", "format=yuv420p"]), // a video keeps every colour until its own encoding
    "-video_track_timescale", String(FPS),
    "-c:v", "libx264", "-preset", "ultrafast", "-crf", VIDEO ? "4" : "22", "-threads", "2",
    mp4Raw,
  ];
  const ff = spawn("ffmpeg", ffArgs, { stdio: ["ignore", "ignore", "pipe"] });
  let err = "";
  ff.stderr.on("data", (d) => (err += d));
  const done = new Promise((res, rej) =>
    ff.on("close", (c) => (c === 0 ? res() : rej(new Error(`ffmpeg preview fail ${c}: ${err}`))))
  );
  return { ff, done };
}

// Build jobs (skipping cache hits!)
const jobs = [];
let cacheHits = 0;
chunks.forEach((ch, ci) => {
  const hasStill = ch.items.some(([f, cnt]) => STILL_FRAME >= f && STILL_FRAME < f + cnt);
  if (PREVIEW) {
    jobs.push({ ci, pack: false, dark: PREVIEW_DARK, themeName: PREVIEW_DARK ? "preview-dark" : "preview", items: ch.items, hash: ch.hash });
  } else if (ch.pack) {
    const cL = CACHE_DIR && `${CACHE_DIR}/L_${ch.hash}.mp4`;
    const cD = CACHE_DIR && `${CACHE_DIR}/D_${ch.hash}.mp4`;
    const sL = CACHE_DIR && `${CACHE_DIR}/L_${ch.hash}.png`;
    const sD = CACHE_DIR && `${CACHE_DIR}/D_${ch.hash}.png`;
    if (CACHE_DIR && fs.existsSync(cL) && fs.existsSync(cD) && (!hasStill || (fs.existsSync(sL) && fs.existsSync(sD)))) {
      fs.copyFileSync(cL, `${WORK_DIR}/film_c${ci}.mp4`);
      fs.copyFileSync(cD, `${WORK_DIR}/film-dark_c${ci}.mp4`);
      if (hasStill) {
        fs.copyFileSync(sL, `${OUT_DIR}/film.png`);
        fs.copyFileSync(sD, `${OUT_DIR}/film-dark.png`);
      }
      cacheHits++;
    } else {
      jobs.push({ ci, pack: true, dark: false, items: ch.items, hash: ch.hash });
    }
  } else {
    for (const [tn, dk, prefix] of [["film", false, "L"], ["film-dark", true, "D"]]) {
      const cF = CACHE_DIR && `${CACHE_DIR}/${prefix}_${ch.hash}.mp4`;
      const cS = CACHE_DIR && `${CACHE_DIR}/${prefix}_${ch.hash}.png`;
      if (CACHE_DIR && fs.existsSync(cF) && (!hasStill || fs.existsSync(cS))) {
        fs.copyFileSync(cF, `${WORK_DIR}/${tn}_c${ci}.mp4`);
        if (hasStill) fs.copyFileSync(cS, `${OUT_DIR}/${tn}.png`);
        cacheHits++;
      } else {
        jobs.push({ ci, pack: false, dark: dk, themeName: tn, prefix, items: ch.items, hash: ch.hash });
      }
    }
  }
});
jobs.sort((a, b) => b.items.length - a.items.length);

console.log(
  `Mode: ${VIDEO ? "VIDEO" : PREVIEW ? "PREVIEW" : "AVIF"} | Bundle: ${(bundleMs / 1000).toFixed(2)}s | Boot+Scan: ${(bootScanMs / 1000).toFixed(2)}s | ${totalFrames}f -> ${unique.length} scanned | ${chunks.length} chunks (${jobs.length} to render, ${cacheHits} cached): [${chunks.map((c) => `${c.items[0][0]}(${c.items.length}${c.pack ? "P" : "N"})`).join(", ")}]`
);

const tPipe0 = performance.now();
let nextJob = 0;
let totalEmitted = 0;

async function workerLoop(workerId) {
  const w = workers[workerId];
  while (true) {
    const ji = nextJob++;
    if (ji >= jobs.length) break;
    const job = jobs[ji];
    const { ci, pack, dark, items, hash } = job;

    // A browser keeps text at the height, in parts of a pixel, where it first drew it. So a run that starts halfway first draws
    // the frames in which the things on its page came in, and the next ones, as some are still hidden when they come in. Without that, still text jumps where two runs meet.
    for (const f of [-1, ...chunks[ci].births]) {
      await w.send("Runtime.evaluate", { expression: `window.__set(${f}, ${dark}, ${pack})` });
      if (f >= 0) await w.captureFrame(0, "-", "-");
    }

    const ticks = [];
    if (pack) {
      const fifoL = `${WORK_DIR}/fifo_L_${ci}`;
      const fifoD = `${WORK_DIR}/fifo_D_${ci}`;
      execFileSync("mkfifo", [fifoL, fifoD]);
      const mp4Lraw = `${WORK_DIR}/film_c${ci}_raw.mp4`;
      const mp4Draw = `${WORK_DIR}/film-dark_c${ci}_raw.mp4`;
      const mp4L = `${WORK_DIR}/film_c${ci}.mp4`;
      const mp4D = `${WORK_DIR}/film-dark_c${ci}.mp4`;

      const encL = spawnFfmpegAv1(fifoL, mp4Lraw, ENC_THREADS);
      const encD = spawnFfmpegAv1(fifoD, mp4Draw, ENC_THREADS);
      await w.uCmd(`OPEN_OUT ${fifoL} ${fifoD}`);

      let savedStill = false;
      for (const [f, cnt] of items) {
        await w.send("Runtime.evaluate", { expression: `window.__set(${f}, false, true)` });
        const isStill = STILL_FRAME >= f && STILL_FRAME < f + cnt;
        const s1 = isStill ? `${WORK_DIR}/film_still.rgb` : "-";
        const s2 = isStill ? `${WORK_DIR}/film-dark_still.rgb` : "-";
        if (isStill) savedStill = true;
        const st = await w.captureFrame(1, s1, s2);
        if (st === "DUP" && ticks.length > 0) ticks[ticks.length - 1] += cnt;
        else { ticks.push(cnt); totalEmitted++; }
      }
      await w.uCmd("CLOSE_OUT");
      // Wait for this worker's 2 encoders before starting next job so active encoders NEVER exceed 2 * WORKERS (RAM cap!)
      await Promise.all([encL.done, encD.done]);
      const bufL = patchMp4VfrDurations(fs.readFileSync(mp4Lraw), ticks, FPS);
      const bufD = patchMp4VfrDurations(fs.readFileSync(mp4Draw), ticks, FPS);
      fs.writeFileSync(mp4L, bufL);
      fs.writeFileSync(mp4D, bufD);
      if (CACHE_DIR) {
        fs.writeFileSync(`${CACHE_DIR}/L_${hash}.mp4`, bufL);
        fs.writeFileSync(`${CACHE_DIR}/D_${hash}.mp4`, bufD);
        if (savedStill) {
          // Encode still PNGs into cache too
          execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", `${W}x${H}`, "-i", `${WORK_DIR}/film_still.rgb`, `${CACHE_DIR}/L_${hash}.png`]);
          execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", `${W}x${H}`, "-i", `${WORK_DIR}/film-dark_still.rgb`, `${CACHE_DIR}/D_${hash}.png`]);
        }
      }
      fs.unlinkSync(mp4Lraw); fs.unlinkSync(mp4Draw);
      fs.unlinkSync(fifoL); fs.unlinkSync(fifoD);
    } else {
      const tn = job.themeName;
      const fifo = `${WORK_DIR}/fifo_${tn}_${ci}`;
      execFileSync("mkfifo", [fifo]);
      const mp4raw = `${WORK_DIR}/${tn}_c${ci}_raw.mp4`;
      const mp4 = `${WORK_DIR}/${tn}_c${ci}.mp4`;
      const enc = PREVIEW ? spawnFfmpegPreview(fifo, mp4raw) : spawnFfmpegAv1(fifo, mp4raw, ENC_THREADS);
      await w.uCmd(`OPEN_OUT ${fifo} -`);

      for (const [f, cnt] of items) {
        await w.send("Runtime.evaluate", { expression: `window.__set(${f}, ${dark}, false)` });
        const isStill = !PREVIEW && STILL_FRAME >= f && STILL_FRAME < f + cnt;
        const s1 = isStill ? `${WORK_DIR}/${tn}_still.rgb` : "-";
        const st = await w.captureFrame(0, s1, "-");
        if (st === "DUP" && ticks.length > 0) ticks[ticks.length - 1] += cnt;
        else { ticks.push(cnt); totalEmitted++; }
      }
      await w.uCmd("CLOSE_OUT");
      await enc.done;
      const buf = patchMp4VfrDurations(fs.readFileSync(mp4raw), ticks, FPS);
      fs.writeFileSync(mp4, buf);
      if (CACHE_DIR && !PREVIEW) {
        fs.writeFileSync(`${CACHE_DIR}/${job.prefix}_${hash}.mp4`, buf);
        const still = `${WORK_DIR}/${tn}_still.rgb`;
        if (items.some(([f, cnt]) => STILL_FRAME >= f && STILL_FRAME < f + cnt)) execFileSync("ffmpeg", ["-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", `${W}x${H}`, "-i", still, `${CACHE_DIR}/${job.prefix}_${hash}.png`]);
      }
      fs.unlinkSync(mp4raw);
      fs.unlinkSync(fifo);
    }
  }
  await w.close();
}

await Promise.all(Array.from({ length: WORKERS }, (_, i) => workerLoop(i)));
const pipeMs = performance.now() - tPipe0;

// --- Stage 4: Zero-reencode concat into AVIF (or preview MP4) + still PNGs ---
const tMux0 = performance.now();
const avifName = (theme) => `${APPLE ? theme.replace("film", "film-apple") : theme}.avif`;
function runCmd(cmd, args) {
  return new Promise((resolve, reject) => {
    const p = spawn(cmd, args, { stdio: ["ignore", "pipe", "pipe"] });
    let err = "";
    p.stderr.on("data", (d) => (err += d));
    p.on("close", (c) => (c === 0 ? resolve() : reject(new Error(`${cmd} failed (${c}): ${err}`))));
  });
}

/** From the first letter typed, which the film has at its end, to the last moment of the logo, which stays a little longer. */
function videoArgs(list) {
  // The film is opened twice: one copy that is cut and put in order would have to wait in memory, all of it.
  const input = ["-f", "concat", "-safe", "0", "-i", list];
  const order = `[0]fps=${FPS},trim=start=${AGAIN},setpts=PTS-STARTPTS[first];[1]fps=${FPS},trim=end=${CLOSE - 0.15},setpts=PTS-STARTPTS[rest];[first][rest]concat=n=2,tpad=stop_mode=clone:stop_duration=0.8`;
  const color = "scale=in_range=pc:in_color_matrix=bt709:out_range=tv:out_color_matrix=bt709:flags=lanczos,format=yuv420p";
  return [...input, ...input, "-filter_complex", `${order},${color}`, "-r", String(FPS), "-c:v", "libx264", "-profile:v", "high", "-level", "4.2", "-preset", "medium", "-crf", "17", "-tune", "animation", "-g", String(FPS * 2),
    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-movflags", "+faststart"];
}

if (PREVIEW) {
  const tn = PREVIEW_DARK ? "preview-dark" : "preview";
  const listPath = `${WORK_DIR}/${tn}_list.txt`;
  fs.writeFileSync(listPath, chunks.map((_, ci) => `file '${WORK_DIR}/${tn}_c${ci}.mp4'`).join("\n") + "\n");
  await runCmd("ffmpeg", ["-loglevel", "error", "-y", ...(VIDEO ? videoArgs(listPath) : ["-f", "concat", "-safe", "0", "-i", listPath, "-c", "copy"]), `${OUT_DIR}/${MP4_NAME}`]);
} else {
  await Promise.all(
    ["film", "film-dark"].map(async (themeName) => {
      const listPath = `${WORK_DIR}/${themeName}_list.txt`;
      fs.writeFileSync(listPath, chunks.map((_, ci) => `file '${WORK_DIR}/${themeName}_c${ci}.mp4'`).join("\n") + "\n");
      await runCmd("ffmpeg", [
        "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", listPath,
        "-c", "copy",
        "-color_range", "pc", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "iec61966-2-1",
        "-loop", "0", "-f", "avif",
        `${OUT_DIR}/${avifName(themeName)}`,
      ]);
      const stillRgb = `${WORK_DIR}/${themeName}_still.rgb`;
      if (fs.existsSync(stillRgb)) {
        await runCmd("ffmpeg", [
          "-loglevel", "error", "-y",
          "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", `${W}x${H}`, "-i", stillRgb,
          `${OUT_DIR}/${themeName}.png`,
        ]);
      }
    })
  );
}
const muxMs = performance.now() - tMux0;
const totalMs = performance.now() - tTotal0;

server.closeAllConnections?.();
server.close();
fs.rmSync(WORK_DIR, { recursive: true, force: true });

console.log(
  `DONE in ${(totalMs / 1000).toFixed(2)}s (bundle=${(bundleMs / 1000).toFixed(2)}s, boot+scan=${(bootScanMs / 1000).toFixed(2)}s, render+encode=${(pipeMs / 1000).toFixed(2)}s, mux=${(muxMs / 1000).toFixed(2)}s, emitted=${totalEmitted})`
);
for (const name of PREVIEW ? [MP4_NAME] : [avifName("film"), avifName("film-dark"), ...(APPLE ? [] : ["film.png", "film-dark.png"])]) {
  const p = `${OUT_DIR}/${name}`;
  if (fs.existsSync(p)) console.log(`  ${name.padEnd(16)}: ${fs.statSync(p).size.toLocaleString()} bytes`);
}
process.exit(0);
