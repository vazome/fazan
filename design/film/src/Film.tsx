import { loadFont } from "@remotion/fonts";
import type { CSSProperties, ReactNode } from "react";
import { AbsoluteFill, Easing, interpolate, staticFile, useCurrentFrame } from "remotion";

loadFont({ family: "Besley", url: staticFile("Besley.ttf"), weight: "400 900" });

// Black and white, with the red of the margin line. The grounds are GitHub's own, so the film has no edge on the page.
const LIGHT = { ground: "#FFFFFF", ink: "#111111", soft: "#5C5C5C", red: "#D92B2B" };
const DARK = { ground: "#0D1117", ink: "#F5F5F5", soft: "#A3A9B1", red: "#E8423E" };

// When each part comes in, in frames (30 a second). The words and results are what `fazan` printed for this invented lease on 26 December 2026.
// The times are Opus 5.6 in evals/results/scores.json; the tokens are in docs/research/measurements.md.
export const T = { shrink: 80, compare: 98, signed: 116, today: 146, draft: 238, check: 262, blocked: 278, fixed: 352, match: 372, facts: 440, tokens: 530, logo: 610, again: 688, end: 700 };
const TEXT = 300; // where text starts, right of the margin line

const ease = { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.bezier(0.16, 1, 0.3, 1) } as const;
const go = (frame: number, from: number, length = 14) => interpolate(frame, [from, from + length], [0, 1], ease);

/** Rises into place at `from`, and is gone again at `to`. */
function Part({ from, to = T.end + 99, y, x = TEXT, who, style, children }: { from: number; to?: number; y: number; x?: number; who?: string; style?: CSSProperties; children: ReactNode }) {
  const frame = useCurrentFrame();
  const seen = go(frame, from);
  if (frame < from || frame >= to) return null;
  return (
    <div style={{ position: "absolute", top: y, left: x, whiteSpace: "nowrap", opacity: seen * (1 - go(frame, to - 8, 8)), transform: `translateY(${(1 - seen) * 22}px)`, ...style }}>
      {who && <Who>{who}</Who>}
      {children}
    </div>
  );
}

/** Both bars grow at one speed, so the shorter time is done first. */
function Bar({ y, seconds, words, color, who }: { y: number; seconds: number; words: string; color: string; who: string }) {
  const done = Math.min(seconds, Math.max(0, useCurrentFrame() - T.facts - 10) * 9);
  return (
    <Part from={T.facts + 4} to={T.logo} y={y} who={who} style={{ color, display: "flex", alignItems: "center" }}>
      <div style={{ width: done * 2.05, height: 54, background: color }} />
      {done === seconds && <b style={{ marginLeft: 28 }}>{words}</b>}
    </Part>
  );
}

/** Who is speaking, in the margin: a box without width, so that it stands on the line of the text beside it. */
const Who = ({ children }: { children: ReactNode }) => (
  <span style={{ display: "inline-block", width: 0, direction: "rtl", position: "relative", left: -92, fontFamily: "Besley", fontSize: 38, fontWeight: 400, lineHeight: 0, color: "var(--ink)" }}>{children}</span>
);

const mono: CSSProperties = { fontFamily: "'DejaVu Sans Mono', monospace", fontSize: 42, fontWeight: 400, lineHeight: 1.4 };

export function Film({ dark, logo }: { dark: boolean; logo: string }) {
  const frame = useCurrentFrame();
  const c = dark ? DARK : LIGHT;
  const small = frame < T.logo ? go(frame, T.shrink, 20) : 0;
  const again = go(frame, T.again, 12);
  const question = frame < T.logo ? 1 - go(frame, T.facts - 8, 8) : again;
  const swap = (wrong: string, right: string) =>
    frame < T.fixed ? <b style={{ color: c.red }}>{wrong}</b> : <b style={{ opacity: go(frame, T.fixed) }}>{right}</b>;
  return (
    <AbsoluteFill style={{ background: c.ground, color: c.ink, fontFamily: "Besley", fontSize: 54, fontWeight: 400, lineHeight: 1.35, ["--ink" as string]: c.ink }}>
      <div style={{ position: "absolute", left: 240, top: 0, width: 7, height: "100%", background: c.red, opacity: 1 - go(frame, T.logo - 8, 8) + again }} />

      <div style={{ position: "absolute", left: TEXT, top: 300 - 254 * small, opacity: question }}>
        <div style={{ position: "absolute", top: 76 - 32 * small }}><Who>You</Who></div>
        <div style={{ fontSize: 76, fontWeight: 700, lineHeight: 1.3, whiteSpace: "nowrap", transform: `scale(${1 - 0.42 * small})`, transformOrigin: "0 0" }}>
          I rented a flat in Madrid<br />on 10 February 2019.<br />How long can I stay?
        </div>
      </div>

      <Part from={T.compare} to={T.draft} y={270} who="Agent" style={mono}>$ fazan compare BOE-A-1994-26003 9</Part>
      <Part from={T.signed} to={T.draft} y={402} who="Fazan">On 10 February 2019</Part>
      <Part from={T.signed} to={T.draft} y={462} style={{ fontSize: 150, fontWeight: 800, lineHeight: 1.2 }}>3 years</Part>
      <Part from={T.signed} to={T.draft} y={668} style={{ fontSize: 40, lineHeight: 1.4 }}>“una duración mínima<br />de <b>tres años</b>”</Part>
      <Part from={T.today} to={T.draft} y={402} x={1000} style={{ color: c.soft }}>Today</Part>
      <Part from={T.today} to={T.draft} y={462} x={1000} style={{ fontSize: 150, fontWeight: 800, lineHeight: 1.2, color: c.soft }}>5 years</Part>
      <Part from={T.today} to={T.draft} y={668} x={1000} style={{ fontSize: 40, lineHeight: 1.4, color: c.soft }}>“una duración mínima<br />de <b>cinco años</b>”</Part>

      <Part from={T.draft} to={T.facts} y={256} who="Agent">You can stay at least {swap("five", "three")} years:</Part>
      <Part from={T.draft} to={T.facts} y={332}>“una duración mínima de {swap("cinco años", "tres años")}”</Part>
      <Part from={T.check} to={T.facts} y={452} style={mono}>$ fazan check</Part>
      <Part from={T.blocked} to={T.fixed} y={560} who="Fazan" style={{ fontSize: 96, fontWeight: 800, color: c.red, lineHeight: 1.2 }}>BLOCKED</Part>
      <Part from={T.blocked + 8} to={T.fixed} y={690} style={{ fontSize: 46, lineHeight: 1.4 }}>the quoted wording is the one of 20261226,<br />not of 20190210</Part>
      <Part from={T.match} to={T.facts} y={560} who="Fazan" style={{ fontSize: 96, fontWeight: 800, lineHeight: 1.2 }}>QUOTATIONS MATCH</Part>
      <Part from={T.match + 8} to={T.facts} y={690} style={{ fontSize: 46 }}>Article 9 of the tenancy act, boe.es</Part>

      <Part from={T.facts} to={T.logo} y={90} style={{ fontSize: 60, fontWeight: 700 }}>Finding 12 official documents<span style={{ fontSize: 44, fontWeight: 400, color: c.soft }}>, Opus 5.6</span></Part>
      <Bar y={212} seconds={206} words="3 min 26 s" color={c.ink} who="Fazan" />
      <Bar y={326} seconds={445} words="7 min 25 s" color={c.soft} who="Without" />
      <Part from={T.tokens} to={T.logo} y={540} style={{ fontSize: 60, fontWeight: 700 }}>Reading the law of this lease</Part>
      <Part from={T.tokens + 6} to={T.logo} y={640} who="Fazan" style={{ fontWeight: 700 }}>5,795 tokens</Part>
      <Part from={T.tokens + 12} to={T.logo} y={736} who="Without" style={{ color: c.soft }}>51,648 tokens, for the whole act</Part>

      {frame >= T.logo && (
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", opacity: go(frame, T.logo) * (1 - go(frame, T.again - 10, 10)) }}>
          <div style={{ width: 860 }} dangerouslySetInnerHTML={{ __html: logo.replaceAll("#12382F", c.ink).replaceAll("#D92B2B", c.red) }} />
          <div style={{ ...mono, marginTop: 90 }}>$ uv tool install fazan</div>
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
}
