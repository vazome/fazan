// What the four concept films share: Word, Stamp, Bird and Screen. They are proposals, to be looked at beside Film.tsx and Tape.tsx.
import { loadFont } from "@remotion/fonts";
import type { CSSProperties, ReactNode } from "react";
import { Easing, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { AGENTS } from "../agents";

loadFont({ family: "Besley", url: staticFile("Besley.ttf"), weight: "400 900" });
loadFont({ family: "JetBrains Mono", url: staticFile("JetBrainsMono.ttf"), weight: "100 800" });

export const W = 1680, H = 900;
export const BRAND = { pink: "#F2B6BC", green: "#12382F", pale: "#FCF5F5" };
/** The grounds are GitHub's own, so that a film can sit on the page without an edge. `render.mjs` needs the first four. */
export type Look = { ground: string; ink: string; soft: string; red: string; pink: string; green: string; pale: string };
export const LIGHT: Look = { ground: "#FFFFFF", ink: "#12382F", soft: "#48665E", red: "#D92B2B", ...BRAND };
export const DARK: Look = { ground: "#0D1117", ink: "#FCF5F5", soft: "#9DB5AA", red: "#E8423E", ...BRAND };

export const ARRIVE = Easing.bezier(0.16, 1, 0.3, 1);
export const MOVE = Easing.bezier(0.65, 0, 0.15, 1);
export const LEAVE = Easing.bezier(0.5, 0, 0.9, 0.4);
export const FALL = Easing.bezier(0.55, 0, 1, 0.6);
export const SPRING = Easing.bezier(0.3, 1.5, 0.45, 1);
export const mix = (a: number, b: number, k: number) => a + (b - a) * k;
export const UNSEEN = 0.0005; // painted, but too faint to show: see Film.tsx

/** `go`: how far a move is, from 0 to 1. `ring`: a knock at `from` that dies away. */
export function useGo() {
  const now = useCurrentFrame() / useVideoConfig().fps;
  const go = (from: number, length: number, easing = ARRIVE) => interpolate(now, [from, from + length], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing });
  const ring = (from: number, speed = 38, fade = 7) => (now < from || now > from + 5 / fade ? 0 : Math.sin((now - from) * speed) * Math.exp((from - now) * fade));
  return { now, go, ring };
}

export const box = (left: number, top: number, width: number, height: number, style?: CSSProperties): CSSProperties => ({ position: "absolute", left, top, width, height, ...style });

/** Words that stand on `base`. They come up from behind it at `from`, and drop back at `to`. */
export function Words({ x, base, size, from, to, weight = 800, color, style, children }: { x: number; base: number; size: number; from?: number; to?: number; weight?: number; color?: string; style?: CSSProperties; children: ReactNode }) {
  const { now, go } = useGo();
  if ((from !== undefined && now < from) || (to !== undefined && now >= to)) return null;
  const up = (from === undefined ? 1 : go(from, 0.55)) - (to === undefined ? 0 : go(to - 0.22, 0.22, LEAVE));
  return (
    <div style={{ position: "absolute", left: x, top: base - size * 1.0625, height: size * 1.4, paddingTop: size * 0.05, paddingRight: 20, overflow: "hidden", fontSize: size, fontWeight: weight, lineHeight: 1.2, whiteSpace: "nowrap", color, clipPath: up < 1 ? "inset(0 0 0 0)" : undefined, ...style }}>
      <div style={{ transform: `translateY(${(1 - up) * size * 1.3}px)` }}>{children}</div>
    </div>
  );
}

/** A command, typed. The cursor stays until `done`. */
export function Typed({ from, done = 1e9, to = 1e9, x, base, size = 56, color, style, children }: { from: number; done?: number; to?: number; x: number; base: number; size?: number; color?: string; style?: CSSProperties; children: string }) {
  const { now, go } = useGo();
  if (now < from || now >= to) return null;
  const count = Math.floor((now - from) * 45);
  return (
    <div style={{ position: "absolute", left: x, top: base - size * 1.1, fontFamily: "'JetBrains Mono'", fontWeight: 700, fontSize: size, lineHeight: 1.5, whiteSpace: "pre", color, opacity: Math.max(UNSEEN, 1 - go(to - 0.15, 0.15)), ...style }}>
      {children.slice(0, count)}
      {now < done && <span style={{ display: "inline-block", width: size * 0.5, height: size * 1.05, verticalAlign: size * -0.22, background: "currentColor" }} />}
    </div>
  );
}

/** The marks of the three agents, each half over the next. `rim` is the colour they lie on. */
export const Agents = ({ x, y, size, rim }: { x: number; y: number; size: number; rim: string }) => (
  <div style={box(x, y, size * 2.3, size)}>
    {AGENTS.map(({ name, box: view, edge, art }, i) => (
      <svg key={name} viewBox={view} style={{ position: "absolute", overflow: "visible", left: (2 - i) * size * 0.66, top: 0, width: size, height: size }}>
        <path d={edge} fill={rim} stroke={rim} strokeWidth={i === 2 ? 3.4 : 2.2} strokeLinejoin="round" />
        <g dangerouslySetInnerHTML={{ __html: art }} />
      </svg>
    ))}
  </div>
);

// Parts of assets/logo.svg, in its units. The red line stands at 288 and is 18 wide.
export const HEAD = "M320.6 245.6C297.6 241.1 275.1 248.9 260 263C255.9 266.9 252.3 271.3 249.4 276C235.1 291.2 233.2 314 241.8 338.7Q158.2 348.2 77.4 311.1C84.3 288.7 83.7 261.8 83.3 236.2C83.1 226 82.9 216.1 83.2 206.6C86 159.1 120.2 125.9 165.8 125.9C208.4 125.9 244.2 148.9 260 187.2C261.8 191.6 263.3 196.2 264.6 200.9C289.3 202.8 311.1 219.9 320.6 245.6Z";
export const FACE = "M191.4 162C222.8 162 242.8 183.8 242.8 216.1C242.8 257 213.3 287.4 167.7 296.9L162 282.6C181.9 274.1 192.4 263.6 195.2 250.3C162 254.1 139.2 235.1 139.2 207.6C139.2 181 162 162 191.4 162Z";
export const EYE = { x: 191.4, y: 206.6, r: 15.2 };
export const LOGO = { left: 300, top: 170, width: 1080, scale: 1080 / 1632 };
export const LINE = 288;
/** Where the red line of the logo stands at the end of a film. */
export const REST = { x: LOGO.left + LINE * LOGO.scale, y: LOGO.top + 6 * LOGO.scale, w: 18 * LOGO.scale, h: 500 * LOGO.scale };
export const BEAK = 332, LINES = 530, NAME = 1632;

export const Slice = ({ svg, left, right, shift = 0 }: { svg: string; left: number; right: number; shift?: number }) => (
  <div style={{ position: "absolute", inset: 0, clipPath: `inset(-50px ${(NAME - right) * LOGO.scale}px -50px ${left * LOGO.scale}px)` }}>
    <div style={{ clipPath: `inset(0 ${(NAME - right) * LOGO.scale}px 0 ${left * LOGO.scale}px)`, transform: `translateX(${shift * LOGO.scale}px)` }} dangerouslySetInnerHTML={{ __html: svg }} />
  </div>
);

export const paint = (logo: string, c: { ink: string; red: string }) => logo.replaceAll("#12382F", c.ink).replaceAll("#D92B2B", c.red);

/** The logo, opened out of its red line at `from`: the bird to the left, the lines and the name to the right. Shut again at `to`. */
export function Logo({ svg, ground, from, to }: { svg: string; ground: string; from: number; to: number }) {
  const { now, go } = useGo();
  if (now < from || now >= to + 0.35) return null;
  const open = go(from, 0.6) - go(to + 0.05, 0.3, LEAVE);
  const beak = go(from + 0.35, 0.2, MOVE) - go(to, 0.1, MOVE);
  const name = go(from + 0.2, 0.6) - go(to, 0.25, LEAVE);
  const whole = open === 1 && beak === 1;
  return (
    <div style={box(LOGO.left, LOGO.top, LOGO.width, 512 * LOGO.scale)}>
      {!whole && <Slice svg={svg} left={0} right={LINE} shift={(1 - open) * LINE} />}
      {!whole && <Slice svg={svg} left={LINE + 18} right={LINES} shift={(open - 1) * (LINES - LINE)} />}
      {beak > 0 && (
        <>
          <div style={box(LINE * LOGO.scale - 1, 0, beak * (BEAK - LINE) * LOGO.scale + 1, 512 * LOGO.scale, { background: ground })} />
          <Slice svg={svg} left={whole ? 0 : LINE - 40} right={whole ? LINES : mix(LINE, BEAK, beak)} />
        </>
      )}
      <div style={{ position: "absolute", inset: 0, opacity: Math.max(UNSEEN, Math.min(1, name * 1.2)), transform: `translateX(${(1 - name) * -60}px)` }}><Slice svg={svg} left={LINES} right={NAME} /></div>
    </div>
  );
}

/** Under the logo: how to get it, and the agents it works in. */
export function Install({ from, to, rim }: { from: number; to: number; rim: string }) {
  const { now, go } = useGo();
  if (now < from || now >= to) return null;
  const k = go(from + 0.15, 0.5) - go(to - 0.22, 0.22, LEAVE);
  return (
    <>
      <Words x={300} base={740} size={60} from={from} to={to} style={{ fontFamily: "'JetBrains Mono'", fontWeight: 700 }}>$ uv tool install fazan</Words>
      <div style={{ ...box(0, 0, 1, 1), opacity: Math.max(UNSEEN, k), transform: `translateY(${(1 - k) * 40}px)` }}><Agents x={1194} y={676} size={86} rim={rim} /></div>
    </>
  );
}
