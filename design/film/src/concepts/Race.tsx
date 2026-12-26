import type { CSSProperties } from "react";
import { AbsoluteFill } from "remotion";
import { AGENTS } from "../agents";
import { ARRIVE, BRAND, DARK, EYE, FACE, H, HEAD, Install, LEAVE, LIGHT, Logo, MOVE, REST, SPRING, UNSEEN, W, Words, box, mix, paint, useGo } from "./kit";
export { DARK, LIGHT };

// "The race": the same work twice, against the clock. The picture is the measurement: each half of the frame is a bar, as high as the time
// it took. Fazan is done, and then the bird has to wait.
//
// docs/benchmarks.md: Opus 5.6 found the same 12 documents in 206 seconds with Fazan and 445 without, one run each.
const SECONDS = { with: 206, without: 445 };
const RUN = 7.4; // how long the film takes for the slower one
export const T = { split: 2.5, run: 3.1, done: 3.1 + (RUN * SECONDS.with) / SECONDS.without, end1: 3.1 + RUN, sum: 11.9, logo: 14.9, close: 18.4, end: 19.2 };
export const STILL = 11.4;

const MID = 840, BAR = 16, FULL = 715; // the bars start under the line, and the longer one is this high
const RIGHT = MID + BAR / 2;
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** A clock whose digits all have the same width, so that it does not shake. */
const Clock = ({ children, size }: { children: string; size: number }) => (
  <div style={{ display: "flex", fontSize: size, fontWeight: 800, lineHeight: 1.2 }}>{[...children].map((d, i) => <span key={i} style={{ width: size * (d === ":" ? 0.34 : 0.64), textAlign: "center" }}>{d}</span>)}</div>
);

export function Film({ dark, logo }: { dark: boolean; logo: string }) {
  const { now, go, ring } = useGo();
  const c = dark ? DARK : LIGHT;
  const slow = dark ? { fill: "#34443F", ink: BRAND.pale } : { fill: BRAND.pink, ink: BRAND.green };
  const fast = dark ? { fill: BRAND.pink, ink: BRAND.green } : { fill: BRAND.green, ink: BRAND.pale };

  const spent = Math.max(0, Math.min(RUN, now - T.run)) / RUN * SECONDS.without;
  const time = { slow: Math.min(SECONDS.without, spent), fast: Math.min(SECONDS.with, spent) };
  const leave = go(T.sum - 0.35, 0.4, LEAVE);
  const high = (s: number) => (s / SECONDS.without) * FULL * (1 - leave);
  const lefts = high(time.slow), rights = high(time.fast) + ring(T.done, 26, 7) * 10;
  const split = go(T.split, 0.5, MOVE);

  // The line of the logo parts the frame, and then takes its place in the logo.
  const place = go(T.logo - 0.6, 0.65, MOVE);
  const shut = go(T.close + 0.3, 0.3, LEAVE);
  const line = { x: mix(MID, REST.x + REST.w / 2, place), w: mix(BAR, REST.w, place), top: mix(0, REST.y, place), h: mix(H * split, REST.h, place) * (1 - shut) };
  const gone = go(T.sum + 2.05, 0.3, LEAVE);

  const side = (who: "slow" | "fast", color: string, height: number, inside: boolean) => {
    const x = who === "slow" ? 0 : RIGHT, wide = MID - BAR / 2;
    const clip = inside ? `inset(${H - height}px 0 0 0)` : `inset(0 0 ${height}px 0)`;
    return (
      <div style={box(x, 0, wide, H, { clipPath: clip, background: inside ? (who === "slow" ? slow.fill : fast.fill) : undefined, color, overflow: "hidden" })}>
        <div style={{ opacity: Math.max(UNSEEN, Math.min(1, go(T.split + 0.35, 0.3) * 1.2) - leave), transform: `translateY(${(1 - go(T.split + 0.35, 0.5)) * 60}px)`, ...box(0, 0, wide, H) }}>
          <Words x={76} base={650} size={96}>{who === "slow" ? "Alone" : "With Fazan"}</Words>
          <div style={box(62, 612, 700, 290)}><Clock size={236}>{clock(who === "slow" ? time.slow : time.fast)}</Clock></div>
        </div>
      </div>
    );
  };

  // The bird sits on its bar. It looks at you, at the other one, at you, nods off, and wakes with a start.
  const sit = go(T.done + 0.25, 0.5, SPRING) - go(T.sum - 0.35, 0.25, LEAVE);
  const nap = go(T.done + 2.3, 0.55, MOVE) - go(T.end1, 0.1);
  const flips: [number, number][] = [[T.done + 0.95, -1], [T.done + 1.75, 1], [T.end1 + 0.12, -1], [T.end1 + 0.75, 1]];
  const face = flips.reduce((at, [when, to]) => mix(at, to, go(when, 0.16, MOVE)), 1);
  const blink = Math.max(0, ...[T.done + 0.7, T.done + 1.4, T.done + 1.55, T.end1 + 0.5].map((at) => 1 - Math.abs(now - at) / 0.07));
  const shutEye = Math.max(blink, nap);
  const breath = nap * Math.sin((now - T.done) * 4.2) * 3;
  const wake = ring(T.end1, 30, 6) * -16;
  const BIRD = 1.62;
  const birdX = RIGHT + (MID - BAR / 2) / 2 + 100, birdY = H - rights - (330 - 118) * BIRD * sit + nap * 26 + breath + wake;

  const found = (from: number, x: number, base: number, color: string) => <Words x={x} base={base} size={92} from={from} to={T.sum - 0.12} color={color}>12 of 12</Words>;
  const stay: CSSProperties = { opacity: Math.max(UNSEEN, 1 - gone) };
  const mark = AGENTS[2];

  return (
    <AbsoluteFill data-colors="" style={{ background: c.ground, color: c.ink, fontFamily: "Besley", fontVariantLigatures: "none", overflow: "hidden" }}>
      {(now < T.split || now >= T.end - 0.45) && ["Find 12", "official", "documents."].map((words, i) => <Words key={words} x={82} base={250 + i * 206} size={214} from={now < T.split ? undefined : T.end - 0.45} to={now < T.split ? T.split : undefined}>{words}</Words>)}
      {(now < T.split || now >= T.end - 0.45) && (
        <div style={{ opacity: Math.max(UNSEEN, now < T.split ? 1 - go(T.split - 0.2, 0.2) : go(T.end - 0.45, 0.4)), ...box(0, 0, 1, 1) }}>
          <svg viewBox={mark.box} style={box(92, 744, 92, 92)}><g dangerouslySetInnerHTML={{ __html: mark.art }} /></svg>
          <Words x={208} base={820} size={84} color={c.soft}>Opus 5.6</Words>
        </div>
      )}

      {now >= T.split + 0.2 && now < T.sum + 0.1 && (
        <>
          {sit > 0 && (
            <div style={box(RIGHT, 0, MID - BAR / 2, H - rights + 4, { overflow: "hidden" })}>
              <svg viewBox="70 118 260 236" style={{ position: "absolute", left: birdX - RIGHT - 130 * BIRD, top: birdY, width: 260 * BIRD, height: 236 * BIRD, overflow: "visible", transform: `scaleX(${face}) rotate(${nap * 15}deg)`, transformOrigin: "38% 90%" }}>
                <path d={HEAD} fill={c.ink} /><path d={FACE} fill={c.red} />
                <ellipse cx={EYE.x} cy={EYE.y} rx={EYE.r} ry={EYE.r * Math.max(0.12, 1 - shutEye)} fill={c.ground} />
              </svg>
            </div>
          )}
          {side("slow", c.ink, lefts, false)}{side("fast", c.ink, rights, false)}
          {side("slow", slow.ink, lefts, true)}{side("fast", fast.ink, rights, true)}
          {found(T.done + 0.1, RIGHT + 76, 126, c.ink)}
          {found(T.end1 + 0.05, 76, 126, c.ink)}
        </>
      )}

      {now >= T.sum && now < T.logo - 0.5 && (
        <div style={{ ...box(0, 0, 1, 1), ...stay }}>
          <Words x={MID + 60} base={256} size={94} from={T.sum + 0.1}>Same 12</Words>
          <Words x={MID + 60} base={372} size={94} from={T.sum + 0.2}>documents.</Words>
          <Words x={MID + 60} base={572} size={94} from={T.sum + 0.65} color={c.red}>Less than</Words>
          <Words x={MID + 60} base={688} size={94} from={T.sum + 0.75} color={c.red}>half the time.</Words>
          <div style={{ ...box(120, 180, 600, 560), transform: `translateX(${(go(T.sum, 0.6, ARRIVE) - 1) * 760}px)` }}>
            <svg viewBox="70 118 260 236" style={box(0, 0, 600, 545)}><path d={HEAD} fill={c.ink} /><path d={FACE} fill={c.red} /><ellipse cx={EYE.x} cy={EYE.y} rx={EYE.r} ry={EYE.r * Math.max(0.12, Math.abs(now - T.sum - 1.3) < 0.07 ? Math.abs(now - T.sum - 1.3) / 0.07 : 1)} fill={c.ground} /></svg>
          </div>
        </div>
      )}

      <Logo svg={paint(logo, c)} ground={c.ground} from={T.logo} to={T.close} />
      <Install from={T.logo + 0.4} to={T.close + 0.15} rim={c.ground} />
      {now >= T.split && line.h > 0 && <div style={{ ...box(0, 0, 1, 1), background: c.red, transformOrigin: "0 0", transform: `translate(${line.x - line.w / 2}px, ${line.top}px) scale(${line.w}, ${line.h})`, opacity: now >= T.logo + 0.5 && now < T.close ? UNSEEN : 1 }} />}
    </AbsoluteFill>
  );
}
