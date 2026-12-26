import type { ReactNode } from "react";
import { AbsoluteFill, Easing } from "remotion";
import { AGENTS } from "../agents";
import { BRAND, DARK, EYE, H, LIGHT, LOGO, MOVE, W, box, mix, paint, useGo } from "./kit";
import { SHAPES } from "./shapes";
export { DARK, LIGHT };

// "The dive": one zoom that never ends. Each scene waits inside the one before: in the dot of a question mark, in a full stop, in the hole
// of an O, in a tunnel of years. The last one waits in the eye of the bird, and it is the first.
//
// The law is article 9 of BOE-A-1994-26003: five years since 6 March 2019, three years in February 2019.
export const T = { draft: 2.7, blocked: 5, tunnel: 7.5, travel: 9, match: 13.6, logo: 16.1, eye: 19.8, end: 20.9 };
export const STILL = 12.6;
const DIVE = 0.95, TRAVEL = 2.5;
const THROUGH = Easing.bezier(0.5, 0, 0.12, 1);

type Spot = { x: number; y: number; scale: number }; // where the next scene lies in this one, and how big
type View = { ground: string; ink: string; soft: string };
const FIT = Math.hypot(W, H) / 2;

const Text = ({ x, base, size, fill, children }: { x: number; base: number; size: number; fill?: string; children: string }) => <path d={SHAPES[children].d} fill={fill} transform={`translate(${x} ${base}) scale(${size / 1000})`} />;

/** The place of a scene inside a letter: a dot is round and holds all of it; the hole of an O is taken by its inner edge. */
function inside(text: string, x: number, base: number, size: number, letter: string): Spot & { rx: number; ry: number } {
  const parts = SHAPES[text].parts.filter(([l]) => l === letter);
  const [, left, top, right, bottom] = [...parts].sort((a, b) => (a[3] - a[1]) * (a[4] - a[2]) - (b[3] - b[1]) * (b[4] - b[2]))[0];
  const r = (Math.min(right - left, bottom - top) / 2) * (size / 1000);
  const scale = (r * 0.97) / FIT;
  return { x: x + ((left + right) / 2) * (size / 1000) - (W / 2) * scale, y: base + ((top + bottom) / 2) * (size / 1000) - (H / 2) * scale, scale, rx: ((right - left) / 2) * (size / 1000), ry: ((bottom - top) / 2) * (size / 1000) };
}

const LEFT = 92;
const Q = inside("can I stay?", LEFT, 772, 226, "?");
const STOP = inside("5 years.", LEFT - 14, 600, 350, ".");
const HOLE = inside("BLOCKED", LEFT - 6, 560, 252, "O");
const YEAR: Spot = { x: 236, y: 214, scale: 0.72 };
const THREE = inside("3 years.", LEFT - 14, 570, 350, ".");
const HOLE2 = inside("QUOTATIONS", LEFT, 420, 184, "O");
const PUPIL: Spot = { x: LOGO.left + EYE.x * LOGO.scale - (W / 2) * ((EYE.r * LOGO.scale * 0.97) / FIT), y: LOGO.top + EYE.y * LOGO.scale - (H / 2) * ((EYE.r * LOGO.scale * 0.97) / FIT), scale: (EYE.r * LOGO.scale * 0.97) / FIT };
const YEARS = ["Today", "2025", "2024", "2023", "2022", "2021", "2020", "March 2019"];

/** The colour of the next scene, in its dot. In an O it lies under the letter (`grow`), which then gives it a clean edge. */
const Hole = ({ spot, fill, grow = 1.02 }: { spot: ReturnType<typeof inside>; fill: string; grow?: number }) => <ellipse cx={spot.x + (W / 2) * spot.scale} cy={spot.y + (H / 2) * spot.scale} rx={spot.rx * grow} ry={spot.ry * grow} fill={fill} />;

export function Film({ dark, logo }: { dark: boolean; logo: string }) {
  const { go } = useGo();
  const c = dark ? DARK : LIGHT;
  // The colours, scene by scene. Each scene has the colour of the thing it hides in.
  const page: View = { ground: c.ground, ink: c.ink, soft: c.soft };
  const answer: View = dark ? { ground: BRAND.pink, ink: BRAND.green, soft: "#48665E" } : { ground: BRAND.green, ink: BRAND.pale, soft: "#9DB5AA" };
  const block: View = { ground: c.red, ink: dark ? c.ground : BRAND.pale, soft: c.ink };
  const time = dark ? [BRAND.green, "#1D4C41"] : [BRAND.pink, "#F9DADD"];
  const right = answer;
  const match: View = dark ? { ground: BRAND.green, ink: BRAND.pale, soft: "#9DB5AA" } : { ground: BRAND.pink, ink: BRAND.green, soft: "#48665E" };
  const timeInk = dark ? BRAND.pale : BRAND.green;

  const scenes: { ground: string; next: Spot; draw: ReactNode; door?: ReactNode }[] = [
    { ground: page.ground, next: Q, door: <Hole spot={Q} fill={answer.ground} />, draw: (
      <g fill={page.ink}>
        <Text x={LEFT} base={158} size={112}>I rented in</Text><Text x={LEFT} base={290} size={112}>February 2019.</Text>
        <Text x={LEFT} base={552} size={226}>How long</Text><Text x={LEFT} base={772} size={226}>can I stay?</Text>
      </g>) },
    { ground: answer.ground, next: STOP, door: <Hole spot={STOP} fill={block.ground} />, draw: (
      <g fill={answer.ink}>
        <Text x={LEFT} base={210} size={96} fill={answer.soft}>Draft answer</Text>
        <Text x={LEFT - 14} base={600} size={350}>5 years.</Text>
      </g>) },
    { ground: block.ground, next: HOLE, draw: (
      <g fill={block.ink}>
        <Hole spot={HOLE} fill={time[0]} grow={1.12} />
        <Text x={LEFT} base={250} size={74}>$ fazan check</Text>
        <Text x={LEFT - 6} base={560} size={252}>BLOCKED</Text>
        <Text x={LEFT} base={720} size={110}>Wrong date</Text>
      </g>) },
    ...YEARS.map((year, i) => ({ ground: time[i % 2], next: YEAR, draw: <Text x={76} base={156} size={118} fill={timeInk}>{year}</Text> })),
    { ground: right.ground, next: THREE, door: <Hole spot={THREE} fill={match.ground} />, draw: (
      <g fill={right.ink}>
        <Text x={LEFT} base={210} size={118}>February 2019</Text>
        <Text x={LEFT - 14} base={570} size={350}>3 years.</Text>
        <Text x={LEFT - 6} base={745} size={96}>“tres años”</Text>
        <Text x={LEFT} base={836} size={60} fill={right.soft}>BOE-A-1994-26003, article 9</Text>
      </g>) },
    { ground: match.ground, next: HOLE2, draw: (
      <g fill={match.ink}>
        <Hole spot={HOLE2} fill={page.ground} grow={1.12} />
        <Text x={LEFT} base={190} size={74}>$ fazan check</Text>
        <Text x={LEFT} base={420} size={184}>QUOTATIONS</Text>
        <Text x={LEFT} base={610} size={184}>MATCH</Text>
      </g>) },
    { ground: page.ground, next: PUPIL, draw: (
      <g fill={page.ink}>
        <g transform={`translate(${LOGO.left} ${LOGO.top}) scale(${LOGO.scale})`} dangerouslySetInnerHTML={{ __html: paint(logo, c).replace(/<svg[^>]*>|<\/svg>|<title>.*?<\/title>/g, "") }} />
        <Text x={300} base={740} size={60}>$ uv tool install fazan</Text>
        {AGENTS.map(({ name, box: view, edge, art }, i) => (
          <svg key={name} viewBox={view} x={1194 + (2 - i) * 86 * 0.66} y={676} width={86} height={86} overflow="visible">
            <path d={edge} fill={page.ground} stroke={page.ground} strokeWidth={i === 2 ? 3.4 : 2.2} strokeLinejoin="round" />
            <g dangerouslySetInnerHTML={{ __html: art }} />
          </svg>
        ))}
      </g>) },
  ];
  const count = scenes.length;

  // How deep we are: 0 in the first scene, 1 in the second. The years go by in one long fall.
  const deep = go(T.draft, DIVE, MOVE) + go(T.blocked, DIVE, MOVE) + go(T.tunnel, DIVE, MOVE) + go(T.travel, TRAVEL, THROUGH) * YEARS.length + go(T.match, DIVE, MOVE) + go(T.logo, DIVE, MOVE) + go(T.eye, T.end - T.eye, MOVE);
  const first = Math.min(count - 1, Math.floor(deep + 1e-9)), part = Math.max(0, deep - first);
  // A zoom of even speed towards the one point that this scene and the next have in common.
  const { next } = scenes[first];
  const zoom = next.scale ** -part, fixed = { x: next.x / (1 - next.scale), y: next.y / (1 - next.scale) };
  let at = { x: fixed.x * (1 - zoom), y: fixed.y * (1 - zoom), scale: zoom };

  const seen: ReactNode[] = [];
  for (let i = first; i < first + 10; i++) {
    const { ground, draw, door, next: spot } = scenes[i % count];
    if (i > first && at.scale < 0.012) break;
    const nested = i > first && scenes[(i - 1) % count].next === YEAR;
    const clear = i === first || nested ? 1 : Math.min(1, Math.max(0, (at.scale - 0.05) * 9)); // the words in a dot come up only when it is big enough
    seen.push(
      <g key={i} transform={`translate(${at.x} ${at.y}) scale(${at.scale})`}>
        {(i === first || nested) && <rect x={i === first && !nested ? -W * 60 : 0} y={i === first && !nested ? -H * 60 : 0} width={i === first && !nested ? W * 121 : W} height={i === first && !nested ? H * 121 : H} fill={ground} />}
        <g opacity={clear}>{draw}{door}</g>
      </g>,
    );
    at = { x: at.x + spot.x * at.scale, y: at.y + spot.y * at.scale, scale: at.scale * spot.scale };
  }
  return (
    <AbsoluteFill data-colors="" style={{ background: scenes[first].ground }}>
      <svg viewBox={`0 0 ${W} ${H}`} style={box(0, 0, W, H)}>{seen}</svg>
    </AbsoluteFill>
  );
}
