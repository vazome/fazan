import { loadFont } from "@remotion/fonts";
import type { CSSProperties, ReactNode } from "react";
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { AGENTS } from "./agents";
import { FLAGS } from "./places";

loadFont({ family: "Besley", url: staticFile("Besley.ttf"), weight: "400 900" });
loadFont({ family: "JetBrains Mono", url: staticFile("JetBrainsMono.ttf"), weight: "100 800" });

// A second film, "Red tape". Its hero is the red of the brand: balduque, the ribbon that ties Spanish case files. The ribbon carries the
// commands, fills the frame when Fazan blocks, takes the viewer back in time, carries the flags, and becomes the line of the logo.
// One flat colour, one thing to read and one picture at a time.
//
// The law is article 9 of BOE-A-1994-26003: five years since 6 March 2019, three years in February 2019.
export const T = {
  ask: 0, draft: 4.1, check: 5.9, blocked: 6.6, time: 8.5, compare: 8.95, travel: 10.5, lands: 12.7, right: 14.6, recheck: 15.2, match: 15.9,
  motto: 18, logo: 21.6, close: 25.2, end: 26.2,
};
export const STILL = 14.3;
type Look = { ground: string; ink: string; soft: string; red: string; fold: string; pink: string; green: string; pale: string };
const BRAND = { pink: "#F2B6BC", green: "#12382F", pale: "#FCF5F5" };
export const LIGHT: Look = { ground: "#FFFFFF", ink: "#12382F", soft: "#48665E", red: "#D92B2B", fold: "#A11B1E", ...BRAND };
export const DARK: Look = { ground: "#0D1117", ink: "#FCF5F5", soft: "#9DB5AA", red: "#E8423E", fold: "#A92A29", ...BRAND };

const ARRIVE = Easing.bezier(0.16, 1, 0.3, 1);
const MOVE = Easing.bezier(0.65, 0, 0.15, 1);
const TRAVEL = Easing.bezier(0.6, 0, 0.12, 1);
const LEAVE = Easing.bezier(0.5, 0, 0.9, 0.4);
const mix = (a: number, b: number, k: number) => a + (b - a) * k;
const UNSEEN = 0.0005; // painted, but too faint to show: see Film.tsx
const W = 1680, H = 900, LEFT = 76;

function useGo() {
  const now = useCurrentFrame() / useVideoConfig().fps;
  return { now, go: (from: number, length: number, easing = ARRIVE) => interpolate(now, [from, from + length], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing }) };
}

/** Words that stand on `base`. They come up from behind it when `from` is given. */
function Words({ x = LEFT, base, size, from, weight = 800, color, style, children }: { x?: number; base: number; size: number; from?: number; weight?: number; color?: string; style?: CSSProperties; children: ReactNode }) {
  const { now, go } = useGo();
  if (from !== undefined && now < from) return null;
  const up = from === undefined ? 1 : go(from, 0.55);
  const top = base - size * 1.0125; // half of the line height, 1.2, and 0.4125 of the size: where Besley has its baseline
  return (
    <div style={{ position: "absolute", left: x, top: top - size * 0.05, height: size * 1.4, paddingTop: size * 0.05, paddingRight: 20, overflow: "hidden", fontSize: size, fontWeight: weight, lineHeight: 1.2, whiteSpace: "nowrap", color, clipPath: up < 1 ? "inset(0 0 0 0)" : undefined, ...style }}>
      <div style={{ transform: `translateY(${(1 - up) * size * 1.3}px)` }}>{children}</div>
    </div>
  );
}

/** A scene in a colour of its own. It wipes over the one before, from right to left: the film goes back in time. */
function Scene({ from, to, ground, ink, wipe = true, children }: { from: number; to: number; ground: string; ink: string; wipe?: boolean; children: ReactNode }) {
  const { now, go } = useGo();
  if (now < from || now >= to) return null;
  const k = wipe ? go(from, 0.5, MOVE) : 1;
  return (
    <AbsoluteFill style={{ background: ground, color: ink, clipPath: k < 1 ? `inset(0 0 0 ${(1 - k) * 100}%)` : undefined }}>
      <AbsoluteFill style={{ transform: `translateX(${(1 - k) * 260}px)` }}>{children}</AbsoluteFill>
    </AbsoluteFill>
  );
}

const TAPE = { y: 690, height: 104 };
const mono: CSSProperties = { position: "absolute", fontFamily: "'JetBrains Mono'", fontWeight: 700, fontSize: 56, lineHeight: `${TAPE.height}px`, whiteSpace: "pre" };

/** A command, typed on the ribbon. */
function Typed({ from, to, x = LEFT, y, color, children }: { from: number; to: number; x?: number; y: number; color: string; children: string }) {
  const { now, go } = useGo();
  if (now < from || now >= to) return null;
  const count = Math.floor((now - from) * 60);
  return (
    <div style={{ ...mono, left: x, top: y, color, opacity: Math.max(UNSEEN, 1 - go(to - 0.15, 0.15)) }}>
      {children.slice(0, count)}
      {count < children.length + 14 && <span style={{ display: "inline-block", width: 28, height: 58, verticalAlign: -12, background: color }} />}
    </div>
  );
}

/** The marks of the three agents, each half over the next. `rim` is the colour they lie on. */
function Agents({ x, y, size, rim }: { x: number; y: number; size: number; rim: string }) {
  return (
    <div style={{ position: "absolute", left: x, top: y, width: size * 2.3, height: size }}>
      {AGENTS.map(({ name, box, edge, art }, i) => (
        <svg key={name} viewBox={box} style={{ position: "absolute", overflow: "visible", left: (2 - i) * size * 0.66, top: 0, width: size, height: size }}>
          <path d={edge} fill={rim} stroke={rim} strokeWidth={i === 2 ? 3.4 : 2.2} strokeLinejoin="round" />
          <g dangerouslySetInnerHTML={{ __html: art }} />
        </svg>
      ))}
    </div>
  );
}

// The head of the bird, its face and its eye, in the units of assets/icon.svg.
const HEAD = "M308.4 247.6C289.7 243.9 271.4 250.3 259.2 261.7C255.9 264.8 253 268.4 250.7 272.2C239.1 284.5 237.6 303 244.5 323Q176.8 330.7 111.4 300.7C116.9 282.5 116.5 260.7 116.1 239.9C115.9 231.7 115.8 223.6 116 216C118.3 177.5 146 150.6 182.9 150.6C217.5 150.6 246.4 169.2 259.2 200.3C260.7 203.8 261.9 207.5 263 211.4C283 212.9 300.7 226.8 308.4 247.6Z";
const FACE = "M203.7 179.8C229.1 179.8 245.3 197.5 245.3 223.7C245.3 256.8 221.4 281.4 184.5 289.1L179.8 277.6C196 270.7 204.5 262.2 206.8 251.4C179.8 254.5 161.4 239.1 161.4 216.8C161.4 195.2 179.8 179.8 203.7 179.8Z";
const Bird = ({ x, y, scale, head, face, height }: { x: number; y: number; scale: number; head: string; face: string; height: number }) => (
  <svg viewBox={`111 150 198 ${height}`} style={{ position: "absolute", left: x, top: y, width: 198 * scale, height: height * scale }}>
    <path d={HEAD} fill={head} /><path d={FACE} fill={face} /><circle cx="203.7" cy="216" r="12.3" fill={head} />
  </svg>
);

const YEAR = 640; // of ribbon for each year on the way back
const YEARS = ["2025", "2024", "2023", "2022", "2021", "2020"];
const ROAD = YEARS.length * YEAR + 1720; // from today to where the law changed: at the end, no year is left on the screen
const STEP = { x: 1078, wide: 102, drop: 278, y: 650 };

/** The ribbon as a road through time. The number stands still while the law does. Where the law changed the ribbon folds, and the other number comes. */
function Road({ c, ink, soft }: { c: Look; ink: string; soft: string }) {
  const { go } = useGo();
  const k = go(T.travel, T.lands - T.travel, TRAVEL);
  const gone = k * ROAD; // how far back
  const left = ROAD - gone; // how far still to the fold
  const fold = STEP.x - left; // where the fold is on the screen
  const down = Math.min(1, Math.max(0, 1 - left / 1150)); // the view goes down with the ribbon
  const drop = down * down * (3 - 2 * down);
  const high = STEP.y - drop * STEP.drop, low = high + STEP.drop, h = TAPE.height;
  const p = (...points: number[][]) => points.map(([x, y]) => `${x},${y}`).join(" ");
  const five = 795 * mix(1, 0.56, drop);
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ position: "absolute", left: 0, top: 0, width: W, height: H }}>
        <polygon fill={c.fold} points={p([fold, high + h], [fold + STEP.wide, high], [fold + STEP.wide, low], [fold, low + h])} />
        <polygon fill={c.red} points={p([fold + STEP.wide, high], [W, high], [W, high + h], [fold, high + h])} />
        {fold > -STEP.wide && <polygon fill={c.red} points={p([0, low], [fold + STEP.wide, low], [fold, low + h], [0, low + h])} />}
      </svg>
      <div style={{ position: "absolute", left: 0, top: 0, width: 1, height: 1, transform: `translate(${mix(LEFT - 14, 1250, drop)}px, ${high}px) scale(${five / 795})`, transformOrigin: "0 0", color: `color-mix(in srgb, ${soft} ${drop * 100}%, ${ink})` }}>
        <Words x={0} base={0} size={795} weight={800}>5</Words>
      </div>
      <Words x={LEFT + 500} base={STEP.y - 24} size={150} style={{ opacity: Math.max(UNSEEN, 1 - go(T.lands - 1.15, 0.3)) }}>years</Words>
      <div style={{ position: "absolute", left: 0, top: 0, width: W, height: 1, transform: `translate(${gone}px, ${high - STEP.y}px)` }}>
        <Words base={850} size={84}>Today</Words>
        <Typed from={T.compare} to={T.lands} y={STEP.y} color={c.pale}>$ fazan compare BOE-A-1994-26003 9</Typed>
      </div>
      {YEARS.map((year, i) => {
        const x = LEFT + gone - (i + 1) * YEAR;
        return x > -400 && x < W && <div key={year} style={{ position: "absolute", left: 0, top: 0, width: W, height: 1, transform: `translate(${x}px, ${high - STEP.y}px)` }}><Words x={0} base={850} size={84}>{year}</Words></div>;
      })}
      {fold > -500 && <div style={{ position: "absolute", left: 0, top: 0, width: W, height: 1, transform: `translate(${fold}px, ${high - STEP.y}px)`, color: soft }}><Words x={150} base={844} size={64}>March 2019</Words></div>}
      {fold > 0 && (
        <div style={{ position: "absolute", left: 0, top: 0, width: W, height: 1, transform: `translate(${fold - STEP.x}px, ${low - STEP.y}px)` }}>
          <Words x={LEFT - 14} base={STEP.y} size={795}>3</Words>
          <Words x={LEFT + 490} base={STEP.y - 24} size={150}>years</Words>
          <Words base={850} size={84}>February 2019</Words>
        </div>
      )}
      <Words base={STEP.y + 76} size={68} from={T.lands + 0.05} color={c.pale}>“tres años”</Words>
    </>
  );
}

// As in Film.tsx: the logo in its own units, opened out of its red line.
const LOGO = { left: 300, top: 190, width: 1080, scale: 1080 / 1632 };
const LINE = 288, BEAK = 332, LINES = 530, NAME = 1632;
const Slice = ({ svg, left, right, shift = 0 }: { svg: string; left: number; right: number; shift?: number }) => (
  <div style={{ position: "absolute", inset: 0, clipPath: `inset(-50px ${(NAME - right) * LOGO.scale}px -50px ${left * LOGO.scale}px)` }}>
    <div style={{ clipPath: `inset(0 ${(NAME - right) * LOGO.scale}px 0 ${left * LOGO.scale}px)`, transform: `translateX(${shift * LOGO.scale}px)` }} dangerouslySetInnerHTML={{ __html: svg }} />
  </div>
);

function Logo({ svg, ground }: { svg: string; ground: string }) {
  const { go } = useGo();
  const open = go(T.logo + 0.65, 0.6) - go(T.close + 0.05, 0.3, LEAVE);
  const beak = go(T.logo + 1, 0.2, MOVE) - go(T.close, 0.1, MOVE);
  const whole = open === 1 && beak === 1;
  const name = go(T.logo + 0.85, 0.6) - go(T.close, 0.25, LEAVE);
  if (open <= 0) return null;
  return (
    <div style={{ position: "absolute", left: LOGO.left, top: LOGO.top, width: LOGO.width, height: 512 * LOGO.scale }}>
      {!whole && <Slice svg={svg} left={0} right={LINE} shift={(1 - open) * LINE} />}
      {!whole && <Slice svg={svg} left={LINE + 18} right={LINES} shift={(open - 1) * (LINES - LINE)} />}
      {beak > 0 && (
        <>
          <div style={{ position: "absolute", left: LINE * LOGO.scale - 1, top: 0, width: beak * (BEAK - LINE) * LOGO.scale + 1, height: "100%", background: ground }} />
          <Slice svg={svg} left={whole ? 0 : LINE - 40} right={whole ? LINES : mix(LINE, BEAK, beak)} />
        </>
      )}
      <div style={{ position: "absolute", inset: 0, opacity: Math.max(UNSEEN, Math.min(1, name * 1.2)), transform: `translateX(${(1 - name) * -60}px)` }}><Slice svg={svg} left={LINES} right={NAME} /></div>
    </div>
  );
}

export function Film({ dark, logo }: { dark: boolean; logo: string }) {
  const { now, go } = useGo();
  const c = dark ? DARK : LIGHT;
  // The two grounds of the brand. The dark film has them the other way round, so that it does not glare.
  const one = dark ? { ground: c.green, ink: c.pale, soft: "#9DB5AA" } : { ground: c.pink, ink: c.green, soft: "#48665E" };
  const two = dark ? { ground: c.pink, ink: c.green, soft: "#48665E" } : { ground: c.green, ink: c.pale, soft: "#9DB5AA" };
  const svg = logo.replaceAll("#12382F", c.ink).replaceAll("#D92B2B", c.red);
  const again = now >= T.end - 0.6;
  const said = (i: number) => (i ? T.ask + 0.1 + i * 1.05 : undefined);

  // The ribbon: a band across the frame. It fills the frame to block, thins out to a rule, takes the flags, and stands up as the line of the logo.
  const full = go(T.blocked, 0.35, MOVE) - go(T.time, 0.45, MOVE);
  const rest = mix(TAPE.y, STEP.y, now >= T.time ? 1 : 0);
  const thin = go(T.match, 0.45, MOVE);
  const flags = go(T.motto, 0.5, MOVE);
  const stand = go(T.logo + 0.05, 0.65, MOVE) - go(T.end - 0.55, 0.5, MOVE);
  const line = { x: LOGO.left + LINE * LOGO.scale, y: LOGO.top + 6 * LOGO.scale, w: 18 * LOGO.scale, h: 500 * LOGO.scale };
  let y = mix(rest, 0, full), h = mix(TAPE.height, H, full);
  if (now >= T.right) { y = mix(mix(STEP.y, 604, thin), 656, flags); h = mix(mix(TAPE.height, 16, thin), 190, flags); }
  if (now >= T.logo + 0.7) { y = TAPE.y; h = TAPE.height; } // for the way back to the first scene
  // It swings upright around its middle, and is pulled tight on the way.
  const tape = { x: mix(W / 2, line.x + line.w / 2, stand), y: mix(y + h / 2, line.y + line.h / 2, stand), length: mix(W + 4, line.h, stand), thick: mix(h, line.w, Math.min(1, stand * 1.6)), turn: -90 * stand };
  const road = now >= T.time + 0.45 && now < T.right + 0.5;

  const question = (loop: boolean) => (
    <>
      <Words base={118} size={64} weight={700} color={one.soft}>You ask</Words>
      <Agents x={LEFT + 300} y={52} size={92} rim={one.ground} />
      {["I rented in February 2019.", "I can stay 5 years, right?", "My landlord says 3."].map((words, i) => (loop && i ? null : <Words key={words} base={300 + i * 150} size={102} from={loop ? undefined : said(i)}>{words}</Words>))}
    </>
  );

  return (
    <AbsoluteFill data-colors="" style={{ background: c.ground, color: c.ink, fontFamily: "Besley", fontVariantLigatures: "none" }}>
      <Scene from={T.ask} to={T.draft + 0.5} wipe={false} {...one}>{question(false)}</Scene>

      <Scene from={T.draft} to={T.blocked + 0.35} ground={c.ground} ink={c.ink}>
        <Words base={104} size={64} weight={700} color={c.soft}>Draft answer</Words>
        <Words base={290} size={186} from={T.draft + 0.15}>Your landlord</Words>
        <Words base={478} size={186} from={T.draft + 0.25}>is wrong.</Words>
        <Words base={630} size={100} from={T.draft + 0.65}>5 years: “cinco años”</Words>
      </Scene>

      <Scene from={T.time} to={T.right + 0.5} wipe={false} {...one}>
        {(road || now < T.time + 0.45) && <Road c={c} {...one} />}
      </Scene>

      <Scene from={T.right} to={T.motto + 0.5} {...two}>
        <Words base={250} size={190} from={T.right + 0.12}>Your landlord</Words>
        <Words base={474} size={190} from={T.right + 0.22}>is right.</Words>
        <Agents x={1120} y={330} size={180} rim={two.ground} />
        {now >= T.match && (
          <>
            <Words x={490} base={736} size={84} from={T.match + 0.15}>QUOTATIONS MATCH</Words>
            <Words x={490} base={840} size={68} weight={700} from={T.match + 0.25}>Source: boe.es</Words>
            <div style={{ position: "absolute", left: 110, top: 604, width: 320, height: 296, overflow: "hidden" }}>
              <div style={{ transform: `translateY(${(1 - go(T.match + 0.1, 0.6)) * 300}px)` }}><Bird x={0} y={22} scale={1.56} head={two.ink} face={c.red} height={180} /></div>
            </div>
          </>
        )}
      </Scene>

      <Scene from={T.motto} to={T.logo + 0.5} {...one}>
        {["Fazan checks", "the law your", "AI quotes."].map((words, i) => <Words key={words} base={205 + i * 190} size={186} from={T.motto + 0.12 + i * 0.12}>{words}</Words>)}
      </Scene>

      <Scene from={T.logo} to={T.end} ground={c.ground} ink={c.ink}>
        <Logo svg={svg} ground={c.ground} />
        <Words x={300} base={760} size={72} from={T.logo + 1.1} style={{ fontFamily: "'JetBrains Mono'", fontWeight: 700, opacity: Math.max(UNSEEN, 1 - go(T.close, 0.2)) }}>$ uv tool install fazan</Words>
      </Scene>

      {again && <Scene from={T.end - 0.55} to={T.end + 1} {...one}>{question(true)}</Scene>}

      {!road && <div style={{ position: "absolute", left: 0, top: 0, width: 1, height: 1, transformOrigin: "50% 50%", background: c.red, transform: `translate(${tape.x - 0.5}px, ${tape.y - 0.5}px) rotate(${tape.turn}deg) scale(${tape.length}, ${tape.thick})` }} />}
      <Typed from={T.check} to={T.blocked + 0.1} y={TAPE.y} color={dark ? c.ground : c.pale}>$ fazan check</Typed>
      <Typed from={T.recheck} to={T.match} y={STEP.y} color={c.pale}>$ fazan check</Typed>

      {now >= T.blocked + 0.15 && now < T.time + 0.45 && (
        <AbsoluteFill style={{ color: dark ? c.ground : c.pale, clipPath: `inset(${y}px 0 ${Math.max(0, H - y - h)}px 0)` }}>
          <div style={{ position: "absolute", left: 0, top: 0, width: 1100, height: 546, overflow: "hidden" }}>
            <div style={{ transform: `translateY(${(1 - go(T.blocked + 0.2, 0.55)) * 520}px)` }}><Bird x={72} y={64} scale={4.92} head={dark ? c.ground : c.pale} face={c.red} height={180} /></div>
          </div>
          <Words base={810} size={257} from={T.blocked + 0.15}>BLOCKED</Words>
          <Words x={1082} base={470} size={82} from={T.blocked + 0.5}>Wrong date</Words>
        </AbsoluteFill>
      )}

      {now >= T.motto + 0.2 && now < T.logo + 0.3 && (
        <div style={{ position: "absolute", left: 0, top: y, width: W, height: h, overflow: "hidden", opacity: Math.max(UNSEEN, 1 - go(T.logo, 0.2)) }}>
          {FLAGS.map((flag, i) => {
            const x = 1700 + i * 236 - go(T.motto + 0.2, 3.6, Easing.bezier(0.2, 0.45, 0.4, 1)) * (1700 + FLAGS.length * 236 - W + 30);
            return x > -220 && x < W && <Img key={flag} src={flag} style={{ position: "absolute", left: 0, top: (h - 144) / 2, width: 216, height: 144, objectFit: "cover", transform: `translateX(${x}px)` }} />;
          })}
        </div>
      )}
    </AbsoluteFill>
  );
}
