import { loadFont } from "@remotion/fonts";
import { Fragment, type CSSProperties, type ReactNode } from "react";
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { AGENTS } from "./agents";
import { ASCENT, DESCENT, EM, OUTLINES } from "./outlines";
import { FLAGS } from "./places";
import spain from "./flags/es.svg";

loadFont({ family: "Besley", url: staticFile("Besley.ttf"), weight: "400 900" });

// Black and white, with the red of the margin line. The grounds and the light ink are GitHub's own, so the film belongs to the page.
export const LIGHT = { ground: "#FFFFFF", ink: "#1F2328", soft: "#5C5C5C", red: "#D92B2B" };
export const DARK = { ground: "#0D1117", ink: "#F5F5F5", soft: "#A3A9B1", red: "#E8423E" };

// The story: a renter and a landlord disagree. The agent answers from memory, with the law of today. The check blocks it, the
// comparison turns the law back from today to the day of the lease, when the minimum was three years, and the answer is put right.
//
// When each part starts, in seconds. The days are those of article 9 of BOE-A-1994-26003, which `fazan compare` prints; the tokens
// are in docs/research/measurements.md. What `fazan` prints is cut to a few easy words, because the film goes by once.
// After the opening, every text stays for at least 0.25 seconds a word, the usual pace of silent reading (238 words a minute, Brysbaert 2019).
export const T = {
  land: 2.6, shrink: 6.3, agent: 7.1, draft: 8.2, check: 11.8, blocked: 13.35, compare: 14.9, time: 16.3, turn: 17.7, lands: 19.8, recheck: 23.2, match: 24.4,
  facts: 26.7, tokens: 27.7, motto: 31.1, logo: 36.3, close: 41.9, again: 43.1, end: 43.5,
};
// When the agent is at work: it thinks and answers until the check blocks it, looks the law up and puts the answer right, and checks again.
const WORK = [[T.agent + 0.4, T.blocked], [T.compare, T.lands + 2.6], [T.recheck - 0.3, T.match]];
export const STILL = 22.6; // shown to people who asked their system for less motion
// What Fazan is, in the scene before the logo.
// Its lines, with their height on the page, their size, and when each one comes.
const MOTTO: [string, number, number, number][] = [
  ["Law for AI agents.", 312, 84, 0], ["Blocks made-up facts and wrong dates.", 442, 42.6, 0.7], ["Saves tokens.", 508, 42.6, 1.3],
];
// What the renter asks, and when each line starts. The first line is the question that the film opens on; the others are typed. The
// cursor waits where the second one starts.
const QUESTION: [number, string][] = [[0, "I rented in Madrid in February 2019."], [3, "I can stay 5 years, right?"], [4.45, "My landlord says 3."]];
const QUESTION_AT = 343; // the middle of its first line, where the margin line starts to grow
const LINE_HEIGHT = 1.3;
const BIG = 0.86; // the size of the question at first, with which its longest line fits the page

// What other people ask, in places whose law Fazan compares by date. The film flies through them to the renter's question, too fast
// to read them all. From the last one passed to the first, with their place around the middle, chosen so that none covers another on the way.
const OTHERS: [string, number, number][] = [
  ["Evicted in Texas?", -5, -358], ["Fired in Austria?", -12, 368], ["Overtime in Japan?", 1043, -399],
  ["Flight cancelled in the EU?", -730, 205], ["Divorce in Portugal?", 891, 580], ["Sick leave in Belgium?", -560, -332],
  ["Deposit back in the UK?", 884, -370], ["Speeding in Utah?", -561, 249], ["Bankrupt in Canada?", -617, 580],
  ["Rent rise in the Netherlands?", 281, -362], ["Custody in Florida?", -14, 580], ["Refund in California?", 8, -378],
  ["Parental leave in Finland?", -24, 580], ["Fined in Czechia?", -857, 236], ["Dismissed in Luxembourg?", 485, -363],
  ["Notice period in Switzerland?", 1050, -504], ["Visa in Australia?", 1002, 580], ["Adoption in Minnesota?", -798, -182],
  ["Holiday pay in Latvia?", -458, -479], ["Rent cap in Catalonia?", 245, -524], ["Laid off in Estonia?", -68, 402],
  ["Inheritance in Hong Kong?", -1050, -313], ["Overcharged in Virginia?", 142, -530], ["Unpaid wages in Slovakia?", 265, 446],
];
const EYE = { x: 870, y: 400, far: 9.5 }; // the point that the flight goes to, and how many times farther than at its end it starts
const TEXT = 300; // where text starts, right of the margin line

// One curve for each kind of move: things arrive and settle, move across the page, or leave.
const ARRIVE = Easing.bezier(0.16, 1, 0.3, 1);
const MOVE = Easing.bezier(0.65, 0, 0.15, 1);
const CLOCK = Easing.bezier(0.45, 0, 0.55, 1);
const REEL = Easing.bezier(0.2, 0.3, 0.2, 1);
const FALL = Easing.bezier(0.55, 0, 0.75, 1);
const TURN = Easing.bezier(0.5, 0, 0.1, 1);
const FLIGHT = Easing.bezier(0.4, 0.35, 0.85, 1);
const SWEEP = Easing.bezier(0.5, 0, 0.65, 0.95);
const HIT = Easing.bezier(0.1, 0.9, 0.2, 1);
const KICK = Easing.bezier(0.2, 1.5, 0.4, 1);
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
      {children.slice(0, letters(now, from, 30))}
      {now < answer && <span style={{ display: "inline-block", width: 24, height: 44, verticalAlign: -9, background: "var(--ink)" }} />}
    </Part>
  );
}

// The renter and the agent write 20 letters a second; commands and what `fazan` prints go at 30. Each letter then stays for the same number of
// frames; a pace that does not divide 60 stutters.
const letters = (now: number, from: number, pace: 20 | 30 = 20) => Math.max(0, Math.floor((now - from) * pace + 0.001));

/** What `fazan` prints, letter by letter. */
function Print({ from, children }: { from: number; children: string }) {
  return <>{children.slice(0, letters(useGo().now, from, 30))}</>;
}

/** How far the page of the question still is: 1 when it has arrived. The flight starts at the end of the film, so that the loop has no seam. */
function distance(now: number) {
  const clock = now > T.close ? now - T.end : now;
  return EYE.far ** (1 - interpolate(clock, [T.again - T.end, T.land], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: FLIGHT }));
}

/** Where each letter starts, and where the text ends, in units of the font. */
function places(text: string, weight: number) {
  const { letters, kerns } = OUTLINES[weight];
  const at = [0];
  [...text].forEach((letter, i) => at.push(at[i] + letters[letter][0] + (kerns[text.slice(i, i + 2)] ?? 0)));
  return at;
}

const glyph = (weight: number, letter: string) => `letter-${weight}-${letter.charCodeAt(0)}`;

/** A page for text that is zoomed, drawn as outlines: painted text would turn soft and sharp by turns on the way. `letters` are all that it needs. */
const Sheet = ({ weight, letters, style, children }: { weight: number; letters: string; style?: CSSProperties; children: ReactNode }) => (
  <svg width="1680" height="900" style={{ position: "absolute", left: 0, top: 0, overflow: "visible", fill: "var(--ink)", ...style }}>
    <defs>{[...new Set(letters)].map((letter) => <path key={letter} id={glyph(weight, letter)} d={OUTLINES[weight].letters[letter][1]} />)}</defs>
    {children}
  </svg>
);

/** A line of text on a `Sheet`, of one unit a letter high, on the line y = 0. */
const Drawn = ({ weight, children }: { weight: number; children: string }) => {
  const at = places(children, weight);
  return <g transform={`scale(${1 / EM} ${-1 / EM})`}>{[...children].map((letter, i) => letter !== " " && <use key={i} href={`#${glyph(weight, letter)}`} x={at[i]} />)}</g>;
};

/** The questions of other people, which fly past on all sides. */
function Others() {
  const { now, go } = useGo();
  if (now >= T.land && now < T.again) return null;
  const far = distance(now);
  const come = now >= T.again ? go(T.again, 0.3, CLOCK) : 1;
  return (
    <Sheet weight={600} letters={OTHERS.map(([words]) => words).join("")}>
      {/* From the farthest to the nearest, which is in front. */}
      {OTHERS.map(([words, x, y], i) => {
        const away = far - 1.25 - i * 0.22 - i * i * 0.004; // from the eye
        if (away < 0.16 || away > 5.5) return null;
        const seen = Math.min(1, (5.5 - away) / 2) * Math.min(1, (away - 0.16) / 0.24) * come;
        const size = 66 / away;
        return (
          <g key={words} opacity={seen} transform={`translate(${EYE.x + x / away - (places(words, 600)[words.length] / EM / 2) * size} ${EYE.y + y / away + 0.35 * size}) scale(${size})`}><Drawn weight={600}>{words}</Drawn></g>
        );
      })}
    </Sheet>
  );
}

/** The thin cursor of someone who writes. It takes no room, so the words around it stay where they are. */
const Cursor = () => <span style={{ position: "relative", display: "inline-block", width: 0 }}><span style={{ position: "absolute", left: "0.05em", bottom: "-0.2em", width: "0.07em", height: "1.05em", background: "var(--ink)" }} /></span>;

// Where the quotation stands in the answer: 375 is the width of “Spanish law: “” at 54 px.
const QUOTE = TEXT + 100 + 375;
const READ = { top: 232, height: 158 };

/** `fazan check`: a copy of the margin line leaves it, reads the answer to its end and fades there. How far it is, or null when nothing is being read. */
function reading(now: number) {
  // The first time it goes slower, so that the words can be seen to turn red.
  const [start, length] = now < T.compare ? [T.check + 0.46, 1.35] : [T.recheck + 0.46, 0.95];
  if (now < start || now >= start + length) return null;
  const x = mix(240, 1610, interpolate(now, [start, start + length], [0, 1], { easing: SWEEP }));
  return { x, gone: Math.min(1, Math.max(0, (x - 1130) / 440)) };
}

/** How much of a quotation of this width the line has read, in pixels. */
function read(now: number, width: number) {
  const at = reading(now);
  if (at) return Math.min(width, Math.max(0, at.x + 3.5 - QUOTE));
  return (now >= T.blocked && now < T.recheck) || now >= T.match ? width : 0;
}

/** The reading line, with a trail as long as it is fast. */
function Reader({ red }: { red: string }) {
  const { now } = useGo();
  const at = reading(now);
  if (!at) return null;
  const trail = Math.min(260, Math.max(0, at.x - (reading(now - 0.05)?.x ?? 240)) * 1.6);
  return (
    <div style={{ position: "absolute", left: 0, top: READ.top, width: 267, height: READ.height, opacity: 1 - at.gone, filter: at.gone > 0 ? `blur(${at.gone * 14}px)` : undefined, transform: `translateX(${at.x - 260}px)` }}>
      {trail > 1 && <div style={{ position: "absolute", left: 0, top: 0, width: 260, height: "100%", opacity: 0.3, background: `linear-gradient(90deg, transparent ${100 - trail / 2.6}%, ${red})` }} />}
      <div style={{ position: "absolute", right: 0, top: 0, width: 7, height: "100%", background: red }} />
    </div>
  );
}

/** What is hit by the band swings for a moment and comes to rest. */
const jolt = (now: number) => (now < T.blocked + 0.06 ? 0 : 15 * Math.exp(-7.5 * (now - T.blocked - 0.06)) * Math.sin(24 * (now - T.blocked - 0.06)));

/** What Fazan says: it comes out from behind the margin line, and goes back there. */
function Said({ from, to, y, size, weight = 400, children }: { from: number; to?: number; y: number; size: number; weight?: number; children: ReactNode }) {
  const { now, go } = useGo();
  if (now < from || (to && now >= to)) return null;
  const out = go(from, 0.75, HIT) - (to ? go(to - 0.32, 0.32, LEAVE) : 0);
  return (
    <div style={{ position: "absolute", left: 247, top: y, paddingLeft: TEXT - 247, width: 1433, overflow: "hidden", fontSize: size, fontWeight: weight, lineHeight: 1.3, whiteSpace: "nowrap", maskImage: out < 1 ? `linear-gradient(90deg, #000 ${out * 130 - 30}%, transparent ${out * 130}%)` : undefined }}>
      <span style={{ display: "inline-block", transform: `translateX(${(out - 1) * 420}px)` }}>{children}</span>
    </div>
  );
}

// The two parts of the red line in the drawing of the logo. The bird moves without them: the margin line is its line.
const OWN_LINE = /M306 257[^Z]*ZM288 6[^Z]*Z/;

/** The bird, from behind the margin line. It comes out a little too far and draws back, so that its beak strikes. */
function Bird({ from, to = T.end, svg, clear }: { from: number; to?: number; svg: string; clear?: boolean }) {
  const { now, go } = useGo();
  if (now < from || now >= to) return null;
  const out = go(from, 0.55, KICK) - (to < T.end ? go(to - 0.3, 0.3, LEAVE) : 0);
  return (
    <div style={{ position: "absolute", left: ICON.x - 40, top: 598 - ICON.middle, width: 40 + 288 * TILE + Math.min(1, Math.max(0, out - 0.7) / 0.3) * 46 * TILE, height: 140, overflow: "hidden" }}>
      <div style={{ position: "absolute", left: 40, top: 0, width: 140, height: 140, transform: `translateX(${(1 - out) * 150}px)` }}><Icon who="fazan" logo={svg.replace(OWN_LINE, "")} clear={clear} /></div>
    </div>
  );
}

/** A line that the agent writes, letter by letter. The words that the check is about can be put right later. */
function Answer({ from, next, x, y, children }: { from: number; next: number; x?: number; y: number; children: (string | Checked)[] }) {
  const { now } = useGo();
  let left = letters(now, from);
  return (
    <Part from={from} x={x} y={y} how="typed">
      {children.map((part, i) => {
        const room = Math.max(0, left);
        const words = typeof part === "string" ? part : part.wrong;
        left -= words.length;
        if (typeof part === "string") return <Fragment key={i}>{part.slice(0, room)}</Fragment>;
        return room < words.length ? <b key={i}>{words.slice(0, room)}</b> : <Swap key={i} {...part} />;
      })}
      {now < next && <Cursor />}
    </Part>
  );
}

type Checked = { wrong: string; right: string; widths: [number, number]; red?: string; at: number };

/** A word that the check is about. When it is put right, it rolls over to the right one at `at`. The one the check blocks (`red`) is struck out before. */
function Swap({ wrong, right, widths, red, at }: Checked) {
  const { now, go } = useGo();
  const roll = go(at, 1, MOVE);
  // The quotation is marked as far as the line has read it: the wrong one red and struck out, the right one underlined.
  const marked = red ? read(now, widths[now < T.compare ? 0 : 1] + 8) : 0;
  const word: CSSProperties = { position: "absolute", left: 10, top: 0, fontWeight: 700 };
  // The edges get soft as the roll starts and hard again before it ends, so that no part of a letter snaps in.
  const edge = 22 * Math.min(1, roll * 6, (1 - roll) * 6);
  const soft = edge > 0 ? `linear-gradient(transparent, #000 ${edge}%, #000 ${100 - edge}%, transparent)` : undefined;
  return (
    <span style={{ display: "inline-block", position: "relative", verticalAlign: "bottom", height: 73, width: mix(...widths, roll) }}>
      {/* The window is wider than the word, so that only its upper and lower edges, which are soft, cut the roll. */}
      <span style={{ position: "absolute", left: -10, top: 0, width: 360, height: 73, overflow: "hidden", maskImage: soft }}>
        <span style={{ ...word, opacity: Math.max(UNSEEN, Math.min(1, (0.8 - roll) * 3)), transform: roll > 0 ? `translateY(${-roll * 100}%)` : undefined }}>
          <span style={{ clipPath: red && `inset(0 -10px 0 ${now >= T.compare ? widths[0] + 8 : marked}px)`, display: "inline-block" }}>{wrong}</span>
          {red && (now >= T.compare || marked > 0) && (
            <span style={{ position: "absolute", left: 0, top: 0, color: red, clipPath: `inset(0 ${widths[0] - (now >= T.compare ? widths[0] + 8 : marked)}px 0 -8px)` }}>
              {wrong}
              <span style={{ position: "absolute", left: -4, right: -4, top: 40, height: 6, background: red }} />
            </span>
          )}
        </span>
        <span style={{ ...word, transform: roll < 1 ? `translateY(${(1 - roll) * 100}%)` : undefined }}>
          {right}
          {now >= T.recheck && marked > 0 && <span style={{ position: "absolute", left: 0, top: 65, width: Math.min(widths[1], marked), height: 5, background: "var(--ink)" }} />}
        </span>
      </span>
    </span>
  );
}

/** The fan from the token count, this time with one leaf for each skill. */
function SkillPages({ from, to, soft }: { from: number; to: number; soft: string }) {
  const { now, go } = useGo();
  if (now < from || now >= to + 0.3) return null;
  const seen = go(from, 0.38, CLOCK);
  const spread = go(from + 0.12, 0.6, TURN) * (1 - go(to - 0.1, 0.4, FALL));
  const read = go(from + 0.12, 0.48, CLOCK);
  const gone = go(to, 0.3, LEAVE);
  return (
    <div style={{
      position: "absolute", right: 60, top: 54, display: "flex", alignItems: "center",
      gap: 24, opacity: Math.max(UNSEEN, seen * (1 - gone)),
      transform: `translateY(${12 * (1 - seen) - 16 * gone}px)`,
    }}>
      <div style={{ position: "relative", width: 116, height: 90 }}>
        {[-1, 1, 0].map(side => (
          <div key={side} style={{
            position: "absolute", left: 31, top: 13, width: 54, height: 72,
            boxSizing: "border-box", padding: "13px 10px", background: side ? soft : "var(--ink)",
            outline: "4px solid var(--ground)", transformOrigin: "50% 114px",
            transform: `rotate(${side * 16 * spread}deg) translateY(${side ? -4 * spread : -10 * spread}px)`,
          }}>
            <Lines lengths={side ? [1, 1, 1] : [1, 1, 0.8, 1, 0.55]} thick={4} gap={6} color="var(--ground)" />
          </div>
        ))}
      </div>
      <div style={{
        fontSize: 44, lineHeight: "52px", fontWeight: 600, whiteSpace: "nowrap",
        opacity: Math.max(UNSEEN, read), transform: `translateX(${-12 * (1 - read)}px)`,
      }}>
        Research skills<br /><span style={{ fontWeight: 450, color: soft }}>included</span>
      </div>
    </div>
  );
}

// The logo is drawn in units. Its red line is at 288, 18 wide; the bird and its frame stand left of it, and the beak crosses it.
const TILE = 7 / 18;
const FRAME = "M6 82.5H276V429.5H6ZM21 97.5V414.5H261V97.5Z";
const MARK = { size: 90, step: 54 };
const HOP = { height: 24, length: 0.65, next: 0.17, every: 1.25 };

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
  const open = go(T.tokens, 1.8, SPRING) * (1 - shut);
  const count = Math.round(mix(5795, 51648, go(T.tokens, 1.8, CLOCK)));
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
const BAND = 693; // how far the band of BLOCKED comes out
const PAGE = { width: 1290, height: 700, top: 556 }; // under the answer, which stays where it is

/** The law through time: a pile of its pages. The agent read the one of today; the pile turns back to the day of the lease. */
function Law({ soft, logo }: { soft: string; logo: string }) {
  const { now, go } = useGo();
  const leaves = go(T.recheck - 0.55, 0.55, LEAVE);
  if (now < T.time || leaves === 1) return null;
  const place = YOURS * go(T.turn, 2.9, TURN);
  const marked = go(T.lands + 0.05, 0.7, MOVE);
  return (
    <div style={{ position: "absolute", left: TEXT, top: PAGE.top, width: PAGE.width, height: PAGE.height, transform: `translateY(${(1 - go(T.time, 1.1) + leaves) * 620}px)` }}>
      {PAGES.map((date, i) => {
        const deep = i - place; // 0 is the page on top; those before it have gone past
        if (deep <= -1 || deep > 2.5) return null;
        const past = Math.max(0, -deep), behind = Math.max(0, deep);
        const mine = i === YOURS;
        return (
          <div key={date} style={{ position: "absolute", inset: 0, zIndex: PAGES.length - i, padding: "28px 56px", background: "var(--ground)", border: `4px solid ${soft}`, borderRadius: 6, transformOrigin: "50% 0", opacity: Math.max(UNSEEN, Math.min(1, (2.5 - behind) / 1.5)), transform: `translateY(${past ** 1.3 * 640 - behind * 26}px) scale(${1 - behind * 0.045 + past * 0.05})` }}>
            <div style={{ position: "relative", height: 100, fontSize: 64, fontWeight: 800, lineHeight: "100px", whiteSpace: "nowrap" }}>
              {i === 0 && <div style={{ position: "absolute", left: 0, top: -4, width: 110, height: 120, transform: "scale(0.82)", transformOrigin: "0 50%" }}><Icon who="agent" logo={logo} /></div>}
              <span style={{ position: "absolute", left: i === 0 ? 188 : 0 }}>{mine && <span style={{ marginRight: 28, fontWeight: 400 }}>Your case</span>}{date}</span>
              <span style={{ position: "absolute", right: 0, fontSize: 46, fontWeight: 400, color: soft }}>{date && "Article 9"}</span>
            </div>
            <div style={{ position: "relative", height: 150, margin: "14px 0 24px", fontSize: 116, fontWeight: 800, lineHeight: "142px", whiteSpace: "nowrap" }}>
              {date && (mine ? "tres años" : "cinco años")}
              {date && <span style={{ marginLeft: 56, fontSize: 64, fontWeight: 400, color: soft }}>{mine ? "3" : "5"} years</span>}
              {/* The words that count are marked, from left to right. */}
              {mine && marked > 0 && <div style={{ position: "absolute", left: -24, top: 0, padding: "0 24px", height: 150, background: "var(--ink)", color: "var(--ground)", clipPath: `inset(0 ${(1 - marked) * 100}% 0 0)` }}>tres años</div>}
            </div>
            <Lines lengths={[0.97, 1, 0.94, 0.6]} thick={14} gap={24} color={`color-mix(in srgb, ${soft} 32%, var(--ground))`} />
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
function Motto({ from, y, size, children }: { from: number; y: number; size: number; children: string }) {
  const { now, go } = useGo();
  if (now < from || now >= T.logo) return null;
  const out = go(from, 1.1) - go(T.logo - 0.4, 0.4, LEAVE);
  return (
    <div style={{ position: "absolute", left: 247, top: y, padding: `0 20px 30px ${TEXT - 247}px`, fontSize: size, fontWeight: size > 60 ? 800 : 600, lineHeight: 1.3, whiteSpace: "nowrap", maskImage: out < 1 ? `linear-gradient(90deg, #000 ${out * 125 - 25}%, transparent ${out * 125}%)` : undefined, overflow: "hidden" }}>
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
  const at = (when: number) => mix(-1.6, FLAGS.length - 2, interpolate(when, [start, start + 3.4], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: REEL }));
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

// The mark of GitHub, from its own Octicons (MIT).
const GITHUB = "M6.766 11.328c-2.063-.25-3.516-1.734-3.516-3.656 0-.781.281-1.625.75-2.188-.203-.515-.172-1.609.063-2.062.625-.078 1.468.25 1.968.703.594-.187 1.219-.281 1.985-.281.765 0 1.39.094 1.953.265.484-.437 1.344-.765 1.969-.687.218.422.25 1.515.046 2.047.5.593.766 1.39.766 2.203 0 1.922-1.453 3.375-3.547 3.64.531.344.89 1.094.89 1.954v1.625c0 .468.391.734.86.547C13.781 14.359 16 11.53 16 8.03 16 3.61 12.406 0 7.984 0 3.563 0 0 3.61 0 8.031a7.88 7.88 0 0 0 5.172 7.422c.422.156.828-.125.828-.547v-1.25c-.219.094-.5.156-.75.156-1.031 0-1.64-.562-2.078-1.609-.172-.422-.36-.672-.719-.719-.187-.015-.25-.093-.25-.187 0-.188.313-.328.625-.328.453 0 .844.281 1.25.86.313.452.64.655 1.031.655s.641-.14 1-.5c.266-.265.47-.5.657-.656";
const mono: CSSProperties = { fontFamily: "'DejaVu Sans Mono', monospace", fontSize: 42, fontWeight: 400, lineHeight: 1.4 };
// Widths in Besley without ligatures, of the words that change, bold at 54 px.
const WRONG: [number, number] = [186.3, 146.9], FIVE: [number, number] = [31.5, 31], CINCO: [number, number] = [306.1, 265.6];
const LOGO = { left: 410, top: 208, width: 860, scale: 860 / 1632 };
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
export function Film({ dark, logo, colors, tall }: { dark: boolean; logo: string; colors?: typeof LIGHT; tall?: boolean }) {
  // In a video, which is taller, the margin line runs on above and below the film.
  const over = tall ? 40 : 0;
  const dot = tall ? 7 : 1; // what the line is stretched from: whole pixels at 8/7 of the size too
  const { now, go } = useGo();
  const c = colors ?? (dark ? DARK : LIGHT);
  const looping = now >= T.again;
  const svg = logo.replaceAll("#12382F", c.ink).replaceAll("#D92B2B", c.red);

  // The question comes from far away, among those of other people, and gets out of the way of the answer.
  const small = looping ? 0 : go(T.shrink, 1.1, MOVE);
  const size = mix(BIG, 0.58, small);
  const near = 1 / distance(now);
  const top = mix(300, 44, small);
  // As it gets smaller, its last line finds room beside the one before: first to the right, then up.
  const aside = looping ? 0 : go(T.shrink, 0.75, MOVE), up = looping ? 0 : go(T.shrink + 0.3, 0.8, MOVE);

  // The page moves up from the case to the figures, past the margin line, which stays.
  const page = looping ? 0 : go(T.facts, 1.2, MOVE);
  const at = (when: number) => 900 * interpolate(when, [T.facts, T.facts + 1.2], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: MOVE });
  const speed = at(now + 1 / 120) - at(now - 1 / 120);
  const smear = speed > 6 ? "url(#page)" : undefined;

  // When the answer is blocked, a band comes out of the margin line and bars the way. It goes back when the answer is put right.
  const band = go(T.blocked, 0.5, KICK) - go(T.compare - 0.34, 0.34, LEAVE);

  // The margin line grows out beside the question once that has arrived, up to the top and down to the floor. At the end it becomes the
  // line of the logo, and closes up for the next round.
  const grown = go(T.land - 0.08, 1.1, MOVE);
  const shut = go(T.close + 0.45, 0.45, MOVE);
  const toLogo = go(T.logo - 0.1, 0.95, MOVE);
  const lineX = mix(240, LOGO.left + LINE * LOGO.scale, toLogo);
  const wide = mix(7, 18 * LOGO.scale, toLogo);
  const tallest = mix(900 + 2 * over, 500 * LOGO.scale, toLogo) * (1 - shut);
  const lineY = mix(mix(QUESTION_AT, -over, grown), LOGO.top + (6 + 250 * shut) * LOGO.scale, toLogo);

  // The logo comes out of the line to both sides, then the beak crosses it. It goes back the same way.
  const open = go(T.logo + 0.6, 0.85, ARRIVE) - go(T.close + 0.05, 0.45, LEAVE);
  const beak = go(T.logo + 1.1, 0.3, MOVE) - go(T.close, 0.1, MOVE);
  const whole = open === 1 && beak === 1;

  return (
    <AbsoluteFill style={{ background: c.ground, color: c.ink, fontFamily: "Besley", fontSize: 54, fontWeight: 400, lineHeight: 1.35, fontVariantLigatures: "none", ["--ink" as string]: c.ink, ["--ground" as string]: c.ground }}>
      {grown > 0 && shut < 1 && <div style={{ position: "absolute", left: 0, top: 0, width: dot, height: dot, transformOrigin: "0 0", background: c.red, transform: `translate(${lineX}px, ${lineY}px) scale(${wide / dot}, ${(tallest * grown) / dot})` }} />}

      <Others />
      {smear && <Smear id="page" by={speed / 4} />}
      {page < 1 && (
        <AbsoluteFill style={{ transform: `translateY(${-page * 900}px)`, filter: smear }}>
            {/* The word stands on the line of the first sentence, which shrinks. */}
            <div style={{ position: "absolute", left: 0, width: 208, textAlign: "right", top: 0, fontSize: 38, lineHeight: "73px", opacity: Math.max(UNSEEN, go(T.land, 0.4)) * (looping ? 0 : 1), transform: `translateY(${top + size * 80.8 - 52.2}px)` }}>You</div>
            <Sheet weight={700} letters={QUESTION.map(([, words]) => words).join("")} style={{ opacity: looping ? go(T.again, 0.3) : 1 }}>
              <g transform={`translate(${EYE.x + (TEXT - EYE.x) * near} ${EYE.y + (top - EYE.y) * near}) scale(${76 * size * near})`}>
                {QUESTION.map(([from, words], i) => {
                  const next = QUESTION[i + 1]?.[0] ?? from + 1;
                  if (i > 0 && (now < (i === 1 ? T.land : from) || looping)) return null;
                  const typed = i ? words.slice(0, letters(now, from)) : words;
                  return (
                    <g key={words} transform={`translate(${i === 2 ? aside * places(QUESTION[1][1] + " ", 700).at(-1)! / EM : 0} ${(i === 2 ? 2 - up : i) * LINE_HEIGHT + (LINE_HEIGHT + (ASCENT - DESCENT) / EM) / 2})`}>
                      <Drawn weight={700}>{typed}</Drawn>
                      {i > 0 && now < next && <rect x={places(typed, 700)[typed.length] / EM + 0.05} y={-0.85} width={0.07} height={1.05} />}
                    </g>
                  );
                })}
              </g>
            </Sheet>

          {!looping && <>
          <div style={{ position: "absolute", left: 0, top: 0, width: 1680, height: 480, transform: `translateX(${jolt(now)}px)` }}>
            <Part from={T.agent} x={222 - MARK.size - 2 * MARK.step} y={312 - ICON.middle} style={{ width: 200, height: 140 }}><Icon who="agent" logo={svg} works /></Part>
            <Answer from={T.draft} next={T.draft + 2.3} y={236}>{["Your landlord is ", { wrong: "wrong", right: "right", widths: WRONG, at: T.lands + 1.5 }, ". You can stay ", { wrong: "5", right: "3", widths: FIVE, at: T.lands + 1 }, " years."]}</Answer>
            {/* The flag says whose law it is, and why the quotation is in Spanish. */}
            <Part from={T.draft + 2.3} y={324} how="fade"><div data-colors=""><Img src={spain} style={{ width: 78, height: 52, display: "block", borderRadius: 4 }} /></div></Part>
            <Answer from={T.draft + 2.35} next={T.check} x={TEXT + 100} y={312}>{["Spanish law: “", { wrong: "cinco años", right: "tres años", widths: CINCO, red: c.red, at: T.lands + 0.5 }, "”"]}</Answer>
            <Command from={T.check} answer={T.check + 0.46} to={T.compare} y={420}>$ fazan check</Command>
          </div>
          <Command from={T.compare} answer={T.time} to={T.recheck} y={420}>$ fazan compare BOE-A-1994-26003 9</Command>
          <Command from={T.recheck} answer={T.recheck + 0.46} y={420}>$ fazan check</Command>
          <Reader red={c.red} />
          {band > 0 && (
            <div style={{ position: "absolute", left: 240, top: 535, width: 760, height: 126, overflow: "hidden" }}>
              <div style={{ position: "absolute", left: 0, top: 0, width: 760, height: 126, background: c.red, transform: `translateX(${band * BAND - 760}px)` }}>
                <div style={{ position: "absolute", right: 48, top: 0, color: c.ground, fontSize: 96, fontWeight: 800, lineHeight: "115px", letterSpacing: 2, whiteSpace: "nowrap" }}>BLOCKED</div>
              </div>
            </div>
          )}
          <Bird from={T.blocked} to={T.compare} svg={svg} clear={false} />
          <Said from={T.blocked + 0.22} to={T.compare} y={683} size={54}>Wrong date</Said>
          <Bird from={T.match} svg={svg} />
          <Said from={T.match + 0.04} y={535} size={96} weight={800}>QUOTATIONS MATCH</Said>
          <Said from={T.match + 0.26} y={683} size={54}>Source: boe.es</Said>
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

      {MOTTO.map(([words, y, size, wait]) => <Motto key={words} from={T.motto + wait} y={y} size={size}>{words}</Motto>)}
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
          <Part from={T.logo + 0.85} to={T.close + 0.25} y={0} x={0} style={{ width: LOGO.width, height: "100%" }}>
            <div style={{ position: "relative", width: LOGO.width, height: 512 * LOGO.scale }}><Slice svg={svg} left={LINES} right={NAME} /></div>
          </Part>
        </div>
      )}
      <SkillPages from={T.logo + 2.75} to={T.close} soft={c.soft} />
      <Command from={T.logo + 1.4} answer={T.end} to={T.close + 0.1} x={535} y={560}>$ uv tool install fazan</Command>
      <Part from={T.logo + 2.5} to={T.close + 0.1} x={0} y={656} style={{ ...mono, width: 1680, display: "flex", alignItems: "center", justifyContent: "center", gap: 22 }}>
        <svg viewBox="0 0 16 16" style={{ width: 50, height: 50 }}><path fill="var(--ink)" d={GITHUB} /></svg>vazome/fazan
      </Part>
    </AbsoluteFill>
  );
}
