import { loadFont } from "@remotion/fonts";
import type { CSSProperties, ReactNode } from "react";
import { AbsoluteFill, Easing, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

loadFont({ family: "Besley", url: staticFile("Besley.ttf"), weight: "400 900" });

// Black and white, with the red of the margin line. The grounds are GitHub's own, so the film has no edge on the page.
const LIGHT = { ground: "#FFFFFF", ink: "#111111", soft: "#5C5C5C", red: "#D92B2B" };
const DARK = { ground: "#0D1117", ink: "#F5F5F5", soft: "#A3A9B1", red: "#E8423E" };

// When each part starts, in seconds. The words and results are what `fazan` printed for this invented lease on 26 December 2026.
// The times are Opus 5.6 in evals/results/scores.json; the tokens are in docs/research/measurements.md.
export const T = { shrink: 1.3, compare: 1.7, signed: 2.15, today: 2.85, draft: 4.9, check: 5.9, blocked: 6.4, fixed: 8.4, match: 9.2, facts: 10.9, bars: 11.3, tokens: 13.2, logo: 15.6, close: 18.3, again: 19.05, end: 19.55 };
const TEXT = 300; // where text starts, right of the margin line

// One curve for each kind of move: things arrive and settle, move across the page, or leave.
const ARRIVE = Easing.bezier(0.16, 1, 0.3, 1);
const MOVE = Easing.bezier(0.65, 0, 0.15, 1);
const LEAVE = Easing.bezier(0.5, 0, 0.9, 0.4);
const mix = (a: number, b: number, k: number) => a + (b - a) * k;

/** How far a move is, from 0 to 1, that starts at `from` and takes `length` seconds. */
function useGo() {
  const now = useCurrentFrame() / useVideoConfig().fps;
  return { now, go: (from: number, length: number, easing = ARRIVE) => interpolate(now, [from, from + length], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing }) };
}

/** Rises into place at `from`, and leaves upwards just before `to`. */
function Part({ from, to = T.end, y, x = TEXT, who, style, children }: { from: number; to?: number; y: number; x?: number; who?: string; style?: CSSProperties; children: ReactNode }) {
  const { now, go } = useGo();
  if (now < from || now >= to) return null;
  const seen = go(from, 0.7);
  const gone = go(to - 0.22, 0.22, LEAVE);
  return (
    <div style={{ position: "absolute", top: y, left: x, whiteSpace: "nowrap", opacity: Math.min(1, seen * 1.15) * (1 - gone), transform: `translateY(${(1 - seen) * 44 - gone * 20}px)`, willChange: seen < 1 || gone > 0 ? "transform" : undefined, ...style }}>
      {who && <Who>{who}</Who>}
      {children}
    </div>
  );
}

/** Who is speaking, in the margin: a box without width, so that it stands on the line of the text beside it. */
const Who = ({ children }: { children: ReactNode }) => (
  <span style={{ display: "inline-block", width: 0, direction: "rtl", position: "relative", left: -92, fontFamily: "Besley", fontSize: 38, fontWeight: 400, lineHeight: 0, color: "var(--ink)" }}>{children}</span>
);

/** The wrong word turns red when it is blocked, then rolls over to the right one. Widths are of Besley Bold at 54 px. */
function Swap({ wrong, right, widths, red }: { wrong: string; right: string; widths: [number, number]; red: string }) {
  const { go } = useGo();
  const roll = go(T.fixed, 0.6, MOVE);
  const line: CSSProperties = { position: "absolute", left: 0, top: 0, fontWeight: 700 };
  return (
    <span style={{ display: "inline-block", position: "relative", verticalAlign: "bottom", height: 73, width: mix(...widths, roll), overflow: "hidden" }}>
      <span style={{ ...line, color: `color-mix(in srgb, ${red} ${go(T.blocked, 0.25) * 100}%, var(--ink))`, transform: `translateY(${-roll * 100}%)` }}>{wrong}</span>
      <span style={{ ...line, transform: `translateY(${(1 - roll) * 100}%)` }}>{right}</span>
    </span>
  );
}

/** Both bars grow at one speed and count their time, so the shorter one is done first. */
function Bar({ y, seconds, color, who }: { y: number; seconds: number; color: string; who: string }) {
  const { now } = useGo();
  const done = Math.min(seconds, Math.max(0, now - T.bars) * 235);
  return (
    <Part from={T.facts + 0.1} to={T.logo} y={y} who={who} style={{ color, display: "flex", alignItems: "center" }}>
      <div style={{ width: done * 2.05, height: 54, background: color }} />
      <b style={{ marginLeft: 28, fontVariantNumeric: "tabular-nums" }}>{Math.floor(done / 60)} min {String(Math.floor(done % 60)).padStart(2, "0")} s</b>
    </Part>
  );
}

const mono: CSSProperties = { fontFamily: "'DejaVu Sans Mono', monospace", fontSize: 42, fontWeight: 400, lineHeight: 1.4 };
const huge: CSSProperties = { fontSize: 150, fontWeight: 800, lineHeight: 1.2 };
// Widths in Besley without ligatures: "de " at 40 px, "“una duración mínima de " at 54 px, and the words that change, bold at 54 px.
const DE = 59, UNA = 692.5, FIVE: [number, number] = [109.3, 154.9], CINCO: [number, number] = [306.1, 265.6];
const LOGO = { left: 410, top: 250, width: 860, scale: 860 / 1632 };

export function Film({ dark, logo }: { dark: boolean; logo: string }) {
  const { now, go } = useGo();
  const c = dark ? DARK : LIGHT;
  const looping = now >= T.again;

  // The question: its first line is there from the first frame, so the film never opens on an empty page.
  const small = looping ? 0 : go(T.shrink, 0.75, MOVE);
  const asked = looping ? 0 : 1 - go(T.facts - 0.22, 0.22, LEAVE);
  const line = (i: number) => (i ? (looping ? 0 : go(i * 0.16 - 0.1, 0.7)) : looping ? go(T.again, 0.5) : 1);

  // The margin line becomes the line of the logo, and goes back for the next round.
  const toLogo = go(T.logo, 0.7, MOVE) - go(T.close + 0.36, 0.6, MOVE);
  const open = go(T.logo + 0.6, 0.6, MOVE) - go(T.close, 0.38, MOVE);

  // "cinco años" goes from the law of today into the answer: that is the mistake.
  const fly = go(T.draft - 0.1, 0.75, MOVE);
  const landed = fly === 1;

  return (
    <AbsoluteFill style={{ background: c.ground, color: c.ink, fontFamily: "Besley", fontSize: 54, fontWeight: 400, lineHeight: 1.35, fontVariantLigatures: "none", ["--ink" as string]: c.ink }}>
      <div style={{ position: "absolute", left: 0, top: 0, width: 1, height: 1, transformOrigin: "0 0", background: c.red, transform: `translate(${mix(240, LOGO.left + 288 * LOGO.scale, toLogo)}px, ${mix(0, LOGO.top + 6 * LOGO.scale, toLogo)}px) scale(${mix(7, 18 * LOGO.scale, toLogo)}, ${mix(900, 500 * LOGO.scale, toLogo)})`, opacity: open > 0.5 ? 0 : 1 }} />

      <div style={{ position: "absolute", left: TEXT, top: 0, opacity: looping ? 1 : asked, transform: `translateY(${mix(300, 46, small) - (looping ? 0 : (1 - asked) * 20)}px)`, willChange: "transform" }}>
        <div style={{ position: "absolute", top: mix(76, 44, small), opacity: line(0) }}><Who>You</Who></div>
        <div style={{ fontSize: 76, fontWeight: 700, lineHeight: 1.3, whiteSpace: "nowrap", transform: `scale(${1 - 0.42 * small})`, transformOrigin: "0 0" }}>
          {["I rented a flat in Madrid", "on 10 February 2019.", "How long can I stay?"].map((words, i) => (
            <div key={words} style={{ opacity: line(i), transform: `translateY(${(1 - line(i)) * 44}px)` }}>{words}</div>
          ))}
        </div>
      </div>

      <Part from={T.compare} to={T.draft} y={270} who="Agent" style={mono}>$ fazan compare BOE-A-1994-26003 9</Part>
      <Part from={T.signed} to={T.draft} y={402} who="Fazan">On 10 February 2019</Part>
      <Part from={T.signed + 0.08} to={T.draft} y={462} style={huge}>3 years</Part>
      <Part from={T.signed + 0.16} to={T.draft} y={668} style={{ fontSize: 40, lineHeight: 1.4 }}>“una duración mínima<br />de <b>tres años</b>”</Part>
      <Part from={T.today} to={T.draft} y={402} x={1000} style={{ color: c.soft }}>Today</Part>
      <Part from={T.today + 0.08} to={T.draft} y={462} x={1000} style={{ ...huge, color: c.soft }}>5 years</Part>
      <Part from={T.today + 0.16} to={T.draft} y={668} x={1000} style={{ fontSize: 40, lineHeight: 1.4, color: c.soft }}>“una duración mínima<br />de <b style={{ opacity: fly > 0 ? 0 : 1 }}>cinco años</b>”</Part>

      {fly > 0 && !landed && (
        <b style={{ position: "absolute", left: 0, top: 0, whiteSpace: "nowrap", transformOrigin: "0 0", willChange: "transform", color: `color-mix(in srgb, var(--ink) ${fly * 100}%, ${c.soft})`, transform: `translate(${mix(1000 + DE, TEXT + UNA, fly)}px, ${mix(725, 332, fly)}px) scale(${mix(40 / 54, 1, fly)})` }}>cinco años</b>
      )}
      <Part from={T.draft} to={T.facts} y={256} who="Agent">You can stay at least <Swap wrong="five" right="three" widths={FIVE} red={c.red} /> years:</Part>
      <Part from={T.draft + 0.08} to={T.facts} y={332}>“una duración mínima de <span style={{ opacity: landed ? 1 : 0 }}><Swap wrong="cinco años" right="tres años" widths={CINCO} red={c.red} />”</span></Part>
      <Part from={T.check} to={T.facts} y={452} style={mono}>$ fazan check</Part>
      <Part from={T.blocked} to={T.fixed + 0.1} y={560} who="Fazan" style={{ fontSize: 96, fontWeight: 800, color: c.red, lineHeight: 1.2 }}>BLOCKED</Part>
      <Part from={T.blocked + 0.12} to={T.fixed + 0.1} y={690} style={{ fontSize: 46, lineHeight: 1.4 }}>the quoted wording is the one of 20261226,<br />not of 20190210</Part>
      <Part from={T.match} to={T.facts} y={560} who="Fazan" style={{ fontSize: 96, fontWeight: 800, lineHeight: 1.2 }}>QUOTATIONS MATCH</Part>
      <Part from={T.match + 0.12} to={T.facts} y={690} style={{ fontSize: 46 }}>Article 9 of the tenancy act, boe.es</Part>

      <Part from={T.facts} to={T.logo} y={90} style={{ fontSize: 60, fontWeight: 700 }}>Finding 12 official documents<span style={{ fontSize: 44, fontWeight: 400, color: c.soft }}>, Opus 5.6</span></Part>
      <Bar y={212} seconds={206} color={c.ink} who="Fazan" />
      <Bar y={326} seconds={445} color={c.soft} who="Without" />
      <Part from={T.tokens} to={T.logo} y={540} style={{ fontSize: 60, fontWeight: 700 }}>Reading the law of this lease</Part>
      <Part from={T.tokens + 0.1} to={T.logo} y={640} who="Fazan" style={{ fontWeight: 700 }}>5,795 tokens</Part>
      <Part from={T.tokens + 0.2} to={T.logo} y={736} who="Without" style={{ color: c.soft }}>51,648 tokens, for the whole act</Part>

      {open > 0 && (
        <div style={{ position: "absolute", left: LOGO.left, top: LOGO.top, width: LOGO.width, clipPath: `inset(0 ${mix(81.3, 0, open)}% 0 ${mix(17.6, 0, open)}%)` }} dangerouslySetInnerHTML={{ __html: logo.replaceAll("#12382F", c.ink).replaceAll("#D92B2B", c.red) }} />
      )}
      <Part from={T.logo + 0.85} to={T.close + 0.1} x={547} y={610} style={mono}>$ uv tool install fazan</Part>
    </AbsoluteFill>
  );
}
