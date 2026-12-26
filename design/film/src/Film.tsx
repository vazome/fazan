import { loadFont } from "@remotion/fonts";
import { Fragment, type CSSProperties, type ReactNode } from "react";
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { AGENTS } from "./agents";
import { FLAGS } from "./places";

loadFont({ family: "Besley", url: staticFile("Besley.ttf"), weight: "400 900" });

// Black and white, with the red of the margin line. The grounds and the light ink are GitHub's own, so the film belongs to the page.
export const LIGHT = { ground: "#FFFFFF", ink: "#1F2328", soft: "#5C5C5C", red: "#D92B2B" };
export const DARK = { ground: "#0D1117", ink: "#F5F5F5", soft: "#A3A9B1", red: "#E8423E" };

// The story: a renter and a landlord disagree. The agent answers from memory, with the law of today. The check blocks it, the
// comparison turns the law back from today to the day of the lease, when the minimum was three years, and the answer is put right.
//
// When each part starts, in seconds. The days are those of article 9 of BOE-A-1994-26003, which `fazan compare` prints; the tokens
// are in docs/research/measurements.md. What `fazan` prints is cut to a few easy words, because the film goes by once.
// Every text stays for at least 0.25 seconds a word, the usual pace of silent reading (238 words a minute, Brysbaert 2019).
export const T = {
  shrink: 3.8, agent: 4.35, draft: 5.2, check: 7.3, blocked: 7.85, strike: 8.7, compare: 9.6, time: 10.1, turn: 11.4, lands: 12.8, recheck: 14.9, match: 15.45,
  facts: 17.4, tokens: 18.1, motto: 21, logo: 24.5, close: 27.8, again: 28.55, end: 29.45,
};
// When the agent is at work: it thinks and answers until the check blocks it, looks the law up and puts the answer right, and checks again.
const WORK = [[T.agent + 0.3, T.blocked], [T.compare, T.lands + 1.4], [T.recheck - 0.2, T.match + 0.1]];
export const STILL = 14.4; // shown to people who asked their system for less motion
// What Fazan is, in the scene before the logo.
const MOTTO = ["Legal research", "for AI agents."];
// What the renter types, and when each line starts. The first line is there when the film starts, and is typed at its end.
const QUESTION: [number, string][] = [[0, "I rented in February 2019."], [0.85, "I can stay 5 years, right?"], [1.9, "My landlord says 3."]];
const TEXT = 300; // where text starts, right of the margin line

// One curve for each kind of move: things arrive and settle, move across the page, or leave.
const ARRIVE = Easing.bezier(0.16, 1, 0.3, 1);
const MOVE = Easing.bezier(0.65, 0, 0.15, 1);
const CLOCK = Easing.bezier(0.45, 0, 0.55, 1);
const REEL = Easing.bezier(0.2, 0.3, 0.2, 1);
const FALL = Easing.bezier(0.55, 0, 0.75, 1);
const TURN = Easing.bezier(0.5, 0, 0.1, 1);
const SPRING = Easing.bezier(0.3, 1.25, 0.4, 1);
const LEAVE = Easing.bezier(0.5, 0, 0.9, 0.4);
const mix = (a: number, b: number, k: number) => a + (b - a) * k;

/** How far a move is, from 0 to 1, that starts at `from` and takes `length` seconds. */
function useGo() {
  const now = useCurrentFrame() / useVideoConfig().fps;
  return { now, go: (from: number, length: number, easing = ARRIVE) => interpolate(now, [from, from + length], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing }) };
}

// Too faint to show, but painted: the browser then fixes the height of the text while it is on a whole pixel, and keeps it there.
const UNSEEN = 0.0005;

/** Arrives at `from`, and leaves upwards just before `to`. It rises into place or fades in there. What is `typed` comes letter by letter by itself. */
function Part({ from, to = T.end, y, x = TEXT, how = "rise", style, children }: { from: number; to?: number; y: number; x?: number; how?: "rise" | "fade" | "typed"; style?: CSSProperties; children: ReactNode }) {
  const { now, go } = useGo();
  if (now < from || now >= to) return null;
  const seen = how === "typed" ? 1 : go(from, how === "rise" ? 0.7 : 0.3);
  const gone = to < T.end ? go(to - 0.22, 0.22, LEAVE) : 0;
  const rise = how === "rise" ? (1 - seen) * 44 : 0;
  return (
    <div style={{ position: "absolute", top: y, left: x, whiteSpace: "nowrap", opacity: Math.max(UNSEEN, Math.min(1, seen * 1.15) * (1 - gone)), transform: `translateY(${rise - gone * 20}px)`, ...style }}>
      {children}
    </div>
  );
}

/** A command, typed by the agent. The cursor goes when the answer comes. */
function Command({ from, answer, to, x, y, children }: { from: number; answer: number; to?: number; x?: number; y: number; children: string }) {
  const { now } = useGo();
  return (
    <Part from={from} to={to} x={x} y={y} how="typed" style={mono}>
      {children.slice(0, letters(now, from, 60))}
      {now < answer && <span style={{ display: "inline-block", width: 24, height: 44, verticalAlign: -9, background: "var(--ink)" }} />}
    </Part>
  );
}

// Typing goes at 30 or 60 letters a second, so that each letter stays for the same number of frames: any other pace stutters.
const letters = (now: number, from: number, pace: 30 | 60 = 30) => Math.max(0, Math.floor((now - from) * pace + 0.001));

/** What `fazan` prints, letter by letter. */
function Print({ from, children }: { from: number; children: string }) {
  return <>{children.slice(0, letters(useGo().now, from))}</>;
}

/** The thin cursor of someone who writes. It takes no room, so the words around it stay where they are. */
const Cursor = () => <span style={{ position: "relative", display: "inline-block", width: 0 }}><span style={{ position: "absolute", left: "0.05em", bottom: "-0.2em", width: "0.07em", height: "1.05em", background: "var(--ink)" }} /></span>;

/** A line that the agent writes. A word that the check is about comes whole, as one letter would. */
function Answer({ from, next, y, children }: { from: number; next: number; y: number; children: ReactNode[] }) {
  const { now } = useGo();
  let left = letters(now, from);
  return (
    <Part from={from} y={y} how="typed">
      {children.map((part, i) => {
        const room = Math.max(0, left);
        left -= typeof part === "string" ? part.length : 1;
        return <Fragment key={i}>{typeof part === "string" ? part.slice(0, room) : room > 0 && part}</Fragment>;
      })}
      {now < next && <Cursor />}
    </Part>
  );
}

/** A word that the check is about. It is not typed: it stands there whole, and when it is put right it rolls over to the right one at `at`. The one the check blocks (`red`) is struck out before. */
function Swap({ wrong, right, widths, red, at }: { wrong: string; right: string; widths: [number, number]; red?: string; at: number }) {
  const { go } = useGo();
  const roll = go(at, 0.6, MOVE);
  const word: CSSProperties = { position: "absolute", left: 10, top: 0, fontWeight: 700 };
  // The edges get soft as the roll starts and hard again before it ends, so that no part of a letter snaps in.
  const edge = 22 * Math.min(1, roll * 6, (1 - roll) * 6);
  const soft = edge > 0 ? `linear-gradient(transparent, #000 ${edge}%, #000 ${100 - edge}%, transparent)` : undefined;
  return (
    <span style={{ display: "inline-block", position: "relative", verticalAlign: "bottom", height: 73, width: mix(...widths, roll) }}>
      {/* The window is wider than the word, so that only its upper and lower edges, which are soft, cut the roll. */}
      <span style={{ position: "absolute", left: -10, top: 0, width: 360, height: 73, overflow: "hidden", maskImage: soft }}>
        <span style={{ ...word, color: red && `color-mix(in srgb, ${red} ${go(T.blocked + 0.2, 0.2) * 100}%, var(--ink))`, opacity: Math.max(UNSEEN, Math.min(1, (0.8 - roll) * 3)), transform: roll > 0 ? `translateY(${-roll * 100}%)` : undefined }}>
          {wrong}
          {red && <span style={{ position: "absolute", left: -4, right: -4, top: 40, height: 6, background: red, transformOrigin: "0 0", transform: `scaleX(${go(T.strike, 0.35, MOVE)})` }} />}
        </span>
        <span style={{ ...word, transform: roll < 1 ? `translateY(${(1 - roll) * 100}%)` : undefined }}>{right}</span>
      </span>
    </span>
  );
}

// The logo is drawn in units. Its red line is at 288, 18 wide; the bird and its frame stand left of it, and the beak crosses it.
const TILE = 7 / 18;
const FRAME = "M6 82.5H276V429.5H6ZM21 97.5V414.5H261V97.5Z";
const MARK = { size: 90, step: 54 };
const HOP = { height: 24, length: 0.5, next: 0.13, every: 0.98 };

/** How high a mark is in the wave that runs through the three, from left to right, while the agent works. A wave that would not end in time does not start, so they always come to rest. */
function hop(now: number, place: number) {
  for (const [from, to] of WORK) {
    const wave = Math.floor((now - from - place * HOP.next) / HOP.every);
    const start = from + wave * HOP.every;
    if (wave < 0 || start + 2 * HOP.next + HOP.length > to) continue;
    const part = (now - start - place * HOP.next) / HOP.length;
    if (part < 1) return HOP.height * Math.sin(Math.PI * part) ** 2;
  }
  return 0;
}

/** Who is speaking, as a picture in the margin: the agent (any of the three, so their marks overlap), or Fazan. Fazan's is the logo itself: the margin line is the line that its beak crosses. */
function Icon({ who, logo, clear = true, works = false }: { who: "agent" | "fazan"; logo: string; clear?: boolean; works?: boolean }) {
  const { now } = useGo();
  const box: CSSProperties = { position: "absolute", left: 0, top: 0, width: 340 * TILE, height: 360 * TILE };
  if (who === "agent") {
    return (
      <div data-colors="" style={{ position: "absolute", left: 0, top: ICON.middle - MARK.size / 2, width: MARK.size + 2 * MARK.step, height: MARK.size }}>
        {AGENTS.map(({ name, box, edge, art }, i) => (
          <div key={name} style={{ position: "absolute", left: (2 - i) * MARK.step, top: 0, width: MARK.size, height: MARK.size, transform: `translateY(${works ? -hop(now, 2 - i) : 0}px)` }}>
            <svg viewBox={box} style={{ position: "absolute", overflow: "visible", left: 0, top: 0, width: MARK.size, height: MARK.size }}>
              {/* A rim in the colour of the page keeps each mark apart from the one behind it. */}
              {i > 0 && <path d={edge} fill="var(--ground)" stroke="var(--ground)" strokeWidth={i === 2 ? 4 : 2.2} strokeLinejoin="round" />}
              <g dangerouslySetInnerHTML={{ __html: art }} />
            </svg>
          </div>
        ))}
      </div>
    );
  }
  return (
    <>
      {clear && <span style={{ position: "absolute", left: 287 * TILE, top: (196 - 76) * TILE, width: 20 * TILE, height: 62 * TILE, background: "var(--ground)" }} />}
      <svg viewBox="0 76 334 360" style={{ ...box, width: 334 * TILE }} dangerouslySetInnerHTML={{ __html: logo.replace(/<svg[^>]*>|<\/svg>/g, "") }} />
    </>
  );
}
const ICON = { x: 240 - 288 * TILE, middle: 180 * TILE }; // stands on the margin line

/** Digits of one width, so that a running count does not shake. (The font has such digits, but its zero stays thin in bold.) */
const Count = ({ children }: { children: string }) => (
  <>{children.split(/(\d)/).map((part, i) => (i % 2 ? <span key={i} style={{ display: "inline-block", width: "0.64em", textAlign: "center" }}>{part}</span> : part))}</>
);

/** Lines of text, too small to read. */
const Lines = ({ lengths, thick, gap, color }: { lengths: number[]; thick: number; gap: number; color: string }) => (
  <>{lengths.map((length, i) => <div key={i} style={{ width: `${length * 100}%`, height: thick, marginBottom: gap, background: color }} />)}</>
);

const FAN = { width: 200, height: 264, radius: 420, x: 1222, y: 1000, sheets: 9 };

/** What was read, as sheets of paper. One is what `fazan compare` prints; the whole act is nine times as many tokens, and opens like a hand of cards. */
function Tokens({ soft }: { soft: string }) {
  const { go } = useGo();
  const shut = go(T.motto - 0.45, 0.35, FALL);
  const open = go(T.tokens, 1.3, SPRING) * (1 - shut);
  const count = Math.round(mix(5795, 51648, go(T.tokens, 1.3, CLOCK)));
  const ours = (FAN.sheets - 1) / 2;
  return (
    <>
      <Part from={0} to={T.motto} y={118} style={{ fontSize: 54 }}>This law, in tokens</Part>
      <Part from={0} to={T.motto} y={232} style={{ fontSize: 132, fontWeight: 800, lineHeight: 1.2 }}><Count>5,795</Count></Part>
      <Part from={0} to={T.motto} y={384} style={{ fontSize: 46 }}>with Fazan</Part>
      <Part from={T.tokens} to={T.motto} y={516} style={{ fontSize: 132, fontWeight: 800, lineHeight: 1.2, color: soft }}><Count>{count.toLocaleString("en-GB")}</Count></Part>
      <Part from={T.tokens + 0.1} to={T.motto} y={668} style={{ fontSize: 46, color: soft }}>full law</Part>
      {Array.from({ length: FAN.sheets }, (_, i) => {
        const off = i - ours, mine = off === 0;
        const color = mine ? "var(--ink)" : soft;
        return (
          <div key={i} style={{ position: "absolute", zIndex: FAN.sheets - Math.abs(off), left: FAN.x - FAN.width / 2, top: FAN.y - FAN.radius - FAN.height, width: FAN.width, height: FAN.height, padding: "34px 28px", background: color, outline: "5px solid var(--ground)", transformOrigin: `50% ${FAN.height + FAN.radius}px`, opacity: Math.max(UNSEEN, 1 - go(T.motto - 0.2, 0.2)), transform: `rotate(${off * 7.2 * open}deg) translateY(${mine ? -70 * open : 0}px)` }}>
            <Lines lengths={[1, 1, 0.8, 1, 1, 0.9, 0.5]} thick={11} gap={18} color="var(--ground)" />
          </div>
        );
      })}
    </>
  );
}

// Article 9 as it stood on each date, back from today: `fazan compare` prints both wordings. The last page is behind the one that counts.
const PAGES = ["Today", "2025", "2024", "2023", "2022", "2021", "2020", "March 2019", "February 2019", ""];
const YOURS = 8;
const PAGE = { width: 1290, height: 700, top: 336 };
// How far the page moves up to make room for the law.
const LIFT = 220;

/** The law through time: a pile of its pages. The agent read the one of today; the pile turns back to the day of the lease. */
function Law({ soft, logo }: { soft: string; logo: string }) {
  const { now, go } = useGo();
  const leaves = go(T.recheck - 0.35, 0.35, LEAVE);
  if (now < T.time || leaves === 1) return null;
  const place = YOURS * go(T.turn, 1.9, TURN);
  const marked = go(T.lands + 0.05, 0.45, MOVE);
  return (
    <div style={{ position: "absolute", left: TEXT, top: PAGE.top, width: PAGE.width, height: PAGE.height, transform: `translateY(${(1 - go(T.time, 0.8) + leaves) * 620}px)` }}>
      {PAGES.map((date, i) => {
        const deep = i - place; // 0 is the page on top; those before it have gone past
        if (deep <= -1 || deep > 2.5) return null;
        const past = Math.max(0, -deep), behind = Math.max(0, deep);
        const mine = i === YOURS;
        return (
          <div key={date} style={{ position: "absolute", inset: 0, zIndex: PAGES.length - i, padding: "34px 56px", background: "var(--ground)", border: `4px solid ${soft}`, borderRadius: 6, transformOrigin: "50% 0", opacity: Math.max(UNSEEN, Math.min(1, (2.5 - behind) / 1.5)), transform: `translateY(${past ** 1.3 * 640 - behind * 26}px) scale(${1 - behind * 0.045 + past * 0.05})` }}>
            <div style={{ position: "relative", height: 108, fontSize: 64, fontWeight: 800, lineHeight: "108px", whiteSpace: "nowrap" }}>
              {i === 0 && <div style={{ position: "absolute", left: 0, top: -4, width: 110, height: 120, transform: "scale(0.82)", transformOrigin: "0 50%" }}><Icon who="agent" logo={logo} /></div>}
              <span style={{ position: "absolute", left: i === 0 ? 188 : 0 }}>{mine && <span style={{ marginRight: 28, fontWeight: 400 }}>Your case</span>}{date}</span>
              <span style={{ position: "absolute", right: 0, fontSize: 46, fontWeight: 400, color: soft }}>{date && "Article 9"}</span>
            </div>
            <div style={{ marginTop: 26 }}><Lines lengths={[1, 0.94]} thick={14} gap={24} color={`color-mix(in srgb, ${soft} 32%, var(--ground))`} /></div>
            <div style={{ position: "relative", height: 150, margin: "4px 0 26px", fontSize: 116, fontWeight: 800, lineHeight: "142px", whiteSpace: "nowrap" }}>
              {date && (mine ? "tres años" : "cinco años")}
              {/* The words that count are marked, from left to right. */}
              {mine && marked > 0 && <div style={{ position: "absolute", left: -24, top: 0, padding: "0 24px", height: 150, background: "var(--ink)", color: "var(--ground)", clipPath: `inset(0 ${(1 - marked) * 100}% 0 0)` }}>tres años</div>}
            </div>
            <Lines lengths={[0.97, 1, 0.6]} thick={14} gap={24} color={`color-mix(in srgb, ${soft} 32%, var(--ground))`} />
          </div>
        );
      })}
    </div>
  );
}

/** Blurs a page along its way while it moves fast, as a camera would. */
const Smear = ({ id, by }: { id: string; by: number }) => (
  <svg width="0" height="0" style={{ position: "absolute" }}>
    <filter id={id} x="0" y="-60%" width="100%" height="220%" colorInterpolationFilters="sRGB"><feGaussianBlur stdDeviation={`0 ${by}`} /></filter>
  </svg>
);

/** A line of large type that comes out from behind the margin line, and goes back there. */
function Motto({ from, y, children }: { from: number; y: number; children: string }) {
  const { now, go } = useGo();
  if (now < from || now >= T.logo) return null;
  const out = go(from, 0.8) - go(T.logo - 0.3, 0.3, LEAVE);
  return (
    <div style={{ position: "absolute", left: 247, top: y, padding: `0 20px 30px ${TEXT - 247}px`, fontSize: 104, fontWeight: 800, lineHeight: 1.3, whiteSpace: "nowrap", maskImage: out < 1 ? `linear-gradient(90deg, #000 ${out * 125 - 25}%, transparent ${out * 125}%)` : undefined, overflow: "hidden" }}>
      <span style={{ display: "inline-block", transform: `translateX(${(out - 1) * 160}px)` }}>{children}</span>
    </div>
  );
}

const FLAG = { width: 390, step: 272 };

/** Where the law comes from: one reel of flags that runs past, blurred by its own speed, and settles on one. */
function Flags() {
  const { now, go } = useGo();
  const start = T.motto + 0.3;
  if (now < start || now >= T.logo) return null;
  const at = (when: number) => mix(-1.6, FLAGS.length - 2, interpolate(when, [start, start + 2.8], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: REEL }));
  const place = at(now);
  // The shutter is open for half of a 60th of a second in a camera; a little longer reads as speed on a page.
  const smear = ((at(now + 1 / 120) - at(now - 1 / 120)) * FLAG.step) / 3.2;
  const away = go(T.logo - 0.35, 0.35, LEAVE);
  return (
    <div style={{ position: "absolute", left: 1210, top: 0, width: 420, height: 900, opacity: Math.min(1, go(start, 0.5)) * (1 - away), transform: `translateX(${away * -90}px)`, filter: away > 0 ? `blur(${away * 12}px)` : undefined, maskImage: "linear-gradient(transparent 4%, #000 34%, #000 66%, transparent 96%)" }}>
      <Smear id="flags" by={smear} />
      <div style={{ position: "absolute", inset: 0, filter: smear > 0.15 ? "url(#flags)" : undefined }}>
        {FLAGS.map((flag, i) => {
          const off = i - place;
          const far = Math.min(1, Math.abs(off));
          if (Math.abs(off) > 2.5) return null;
          return (
            <div key={flag} style={{ position: "absolute", left: 210 - FLAG.width / 2, top: 450 - FLAG.step / 2, width: FLAG.width, height: FLAG.step, display: "flex", alignItems: "center", opacity: 1 - far * 0.45, transform: `translateY(${off * FLAG.step}px) scale(${1 - far * 0.24})` }}>
              <Img src={flag} style={{ width: FLAG.width, borderRadius: 6, outline: "2px solid color-mix(in srgb, var(--ink) 14%, transparent)", outlineOffset: -2 }} />
            </div>
          );
        })}
      </div>
    </div>
  );
}

const mono: CSSProperties = { fontFamily: "'DejaVu Sans Mono', monospace", fontSize: 42, fontWeight: 400, lineHeight: 1.4 };
// Widths in Besley without ligatures, of the words that change, bold at 54 px.
const WRONG: [number, number] = [186.3, 146.9], FIVE: [number, number] = [31.5, 31], CINCO: [number, number] = [306.1, 265.6];
const LOGO = { left: 410, top: 250, width: 860, scale: 860 / 1632 };
// Parts of the logo, in its own units: the bird ends at 332 with its beak across the line, the lines of text at 530, and the name follows.
const LINE = 288, BEAK = 332, LINES = 530, NAME = 1632;
/** The part of the logo between two of its x positions, moved by `shift` behind the window from `left` to `right`. */
const Slice = ({ svg, left, right, shift = 0 }: { svg: string; left: number; right: number; shift?: number }) => (
  <div style={{ position: "absolute", inset: 0, clipPath: `inset(-50px ${(NAME - right) * LOGO.scale}px -50px ${left * LOGO.scale}px)` }}>
    <div style={{ clipPath: `inset(0 ${(NAME - right) * LOGO.scale}px 0 ${left * LOGO.scale}px)`, transform: `translateX(${shift * LOGO.scale}px)` }} dangerouslySetInnerHTML={{ __html: svg }} />
  </div>
);

// `render.mjs` draws the film with `will-change` on everything, so that slow moves go in small parts of a pixel. That is only
// steady because each of its browsers draws a run of frames in order: with frames dealt out between tabs, the text shakes.
export function Film({ dark, logo, colors }: { dark: boolean; logo: string; colors?: typeof LIGHT }) {
  const { now, go } = useGo();
  const c = colors ?? (dark ? DARK : LIGHT);
  const looping = now >= T.again;
  const svg = logo.replaceAll("#12382F", c.ink).replaceAll("#D92B2B", c.red);

  // The question, typed. Its first line is typed at the end of the film, so that the film never opens on an empty page.
  const small = looping ? 0 : go(T.shrink, 0.75, MOVE);
  const size = 1 - 0.42 * small;

  // The page moves up from the case to the figures, past the margin line, which stays.
  const page = looping ? 0 : go(T.facts, 0.85, MOVE);
  const at = (when: number) => 900 * interpolate(when, [T.facts, T.facts + 0.85], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: MOVE });
  const speed = at(now + 1 / 120) - at(now - 1 / 120);
  const smear = speed > 6 ? "url(#page)" : undefined;
  // The case makes room for the law. The page only ever moves up.
  const lift = looping ? 0 : LIFT * go(T.compare - 0.25, 0.65, MOVE);

  // When the answer is blocked, a band comes out of the margin line and bars the way. It goes back when the answer is put right.
  const band = go(T.blocked, 0.5) - go(T.compare - 0.3, 0.3, LEAVE);

  // The margin line becomes the line of the logo, and goes back for the next round.
  const toLogo = go(T.logo - 0.1, 0.7, MOVE) - go(T.close + 0.36, 0.6, MOVE);
  const lineX = mix(240, LOGO.left + LINE * LOGO.scale, toLogo);
  const wide = mix(7, 18 * LOGO.scale, toLogo);

  // The logo comes out of the line to both sides, then the beak crosses it. It goes back the same way.
  const open = go(T.logo + 0.4, 0.6, ARRIVE) - go(T.close + 0.05, 0.35, LEAVE);
  const beak = go(T.logo + 0.75, 0.2, MOVE) - go(T.close, 0.1, MOVE);
  const whole = open === 1 && beak === 1;

  return (
    <AbsoluteFill style={{ background: c.ground, color: c.ink, fontFamily: "Besley", fontSize: 54, fontWeight: 400, lineHeight: 1.35, fontVariantLigatures: "none", ["--ink" as string]: c.ink, ["--ground" as string]: c.ground }}>
      <div style={{ position: "absolute", left: 0, top: 0, width: 1, height: 1, transformOrigin: "0 0", background: c.red, transform: `translate(${lineX}px, ${mix(0, LOGO.top + 6 * LOGO.scale, toLogo)}px) scale(${wide}, ${mix(900, 500 * LOGO.scale, toLogo)})` }} />

      {smear && <Smear id="page" by={speed / 4} />}
      {page < 1 && (
        <AbsoluteFill style={{ transform: `translateY(${-page * 900 - lift}px)`, filter: smear }}>
            <div style={{ position: "absolute", left: TEXT, top: 0, transform: `translateY(${mix(300, 46, small)}px)`}}>
              {/* The word stands on the line of the first sentence, which shrinks. */}
              <div style={{ position: "absolute", right: "100%", marginRight: TEXT - 208, top: 0, fontSize: 38, lineHeight: "73px", opacity: looping ? Math.max(UNSEEN, go(T.again, 0.3)) : 1, transform: `translateY(${size * 80.8 - 52.2}px)` }}>You</div>
              <div style={{ fontSize: 76, fontWeight: 700, lineHeight: 1.3, whiteSpace: "nowrap", transform: `scale(${size})`, transformOrigin: "0 0" }}>
                {QUESTION.map(([from, words], i) => {
                  const start = looping ? from + T.again : i ? from : -9;
                  const next = QUESTION[i + 1]?.[0] ?? from + 1;
                  return (looping ? i === 0 : now >= from || i === 0) && (
                    <div key={words}>{words.slice(0, letters(now, start))}{(looping || now < next) && <Cursor />}</div>
                  );
                })}
              </div>
            </div>

          {!looping && <>
          <Part from={T.agent} x={222 - MARK.size - 2 * MARK.step} y={332 - ICON.middle} style={{ width: 200, height: 140 }}><Icon who="agent" logo={svg} works /></Part>
          <Answer from={T.draft} next={T.draft + 0.7} y={256}>{["Your landlord is ", <Swap wrong="wrong" right="right" widths={WRONG} at={T.lands + 0.5} />, "."]}</Answer>
          <Answer from={T.draft + 0.7} next={T.check} y={332}>{["You can stay ", <Swap wrong="5" right="3" widths={FIVE} at={T.lands + 0.35} />, " years: “", <Swap wrong="cinco años" right="tres años" widths={CINCO} red={c.red} at={T.lands + 0.2} />, "”"]}</Answer>
          <Command from={T.check} answer={T.blocked} to={T.compare} y={452}>$ fazan check</Command>
          {band > 0 && (
            <div style={{ position: "absolute", left: 240, top: 560, height: 126, padding: `0 48px 0 ${TEXT - 240}px`, background: c.red, color: c.ground, fontSize: 96, fontWeight: 800, lineHeight: 1.2, letterSpacing: 2, clipPath: `inset(0 ${(1 - band) * 100}% 0 0)` }}><Print from={T.blocked + 0.08}>BLOCKED</Print></div>
          )}
          <Part from={T.blocked} to={T.compare} x={ICON.x} y={623 - ICON.middle} how="fade" style={{ width: 140, height: 140 }}><Icon who="fazan" logo={svg} clear={false} /></Part>
          <Part from={T.blocked + 0.25} to={T.compare} y={708} how="typed"><Print from={T.blocked + 0.4}>Wrong date</Print></Part>
          <Command from={T.compare} answer={T.time} to={T.recheck} y={430}>$ fazan compare BOE-A-1994-26003 9</Command>
          <Command from={T.recheck} answer={T.match} y={LIFT + 306}>$ fazan check</Command>
          <Part from={T.match} x={ICON.x} y={LIFT + 482 - ICON.middle} how="fade" style={{ width: 140, height: 140 }}><Icon who="fazan" logo={svg} /></Part>
          <Part from={T.match} y={LIFT + 424} how="typed" style={{ fontSize: 96, fontWeight: 800, lineHeight: 1.2 }}><Print from={T.match}>QUOTATIONS MATCH</Print></Part>
          <Part from={T.match + 0.6} y={LIFT + 578} how="typed"><Print from={T.match + 0.6}>Source: boe.es</Print></Part>
          </>}
        </AbsoluteFill>
      )}

      <Law soft={c.soft} logo={svg} />

      {page > 0 && now < T.motto && (
        <AbsoluteFill style={{ transform: `translateY(${(1 - page) * 900}px)`, filter: smear }}>
          <Part from={0} to={T.motto} x={ICON.x} y={311 - ICON.middle} style={{ width: 140, height: 140 }}><Icon who="fazan" logo={svg} /></Part>
          <Tokens soft={c.soft} />
        </AbsoluteFill>
      )}

      {MOTTO.map((words, i) => <Motto key={words} from={T.motto + i * 0.35} y={308 + i * 142}>{words}</Motto>)}
      <Flags />

      {open > 0 && (
        <div style={{ position: "absolute", left: LOGO.left, top: LOGO.top, width: LOGO.width, height: 512 * LOGO.scale, transform: `translateX(${lineX - LOGO.left - LINE * LOGO.scale}px)` }}>
          {/* Open, the mark is one piece: two slices side by side would show a hairline where they meet. */}
          {!whole && <Slice svg={svg} left={0} right={LINE} shift={(1 - open) * LINE} />}
          {!whole && <Slice svg={svg} left={LINE + 18} right={LINES} shift={(open - 1) * (LINES - LINE)} />}
          {beak > 0 && (
            <>
              <div style={{ position: "absolute", left: LINE * LOGO.scale - 1, top: 0, width: beak * (BEAK - LINE) * LOGO.scale + 1, height: "100%", background: c.ground }} />
              <Slice svg={svg} left={whole ? 0 : LINE - 40} right={whole ? LINES : mix(LINE, BEAK, beak)} />
            </>
          )}
          <Part from={T.logo + 0.6} to={T.close + 0.2} y={0} x={0} style={{ width: LOGO.width, height: "100%" }}>
            <div style={{ position: "relative", width: LOGO.width, height: 512 * LOGO.scale }}><Slice svg={svg} left={LINES} right={NAME} /></div>
          </Part>
        </div>
      )}
      <Command from={T.logo + 0.95} answer={T.end} to={T.close + 0.1} x={547} y={610}>$ uv tool install fazan</Command>
    </AbsoluteFill>
  );
}
