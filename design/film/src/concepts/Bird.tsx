import { AbsoluteFill } from "remotion";
import { ARRIVE, BRAND, DARK, EYE, FACE, FALL, HEAD, H, Install, LEAVE, LIGHT, LOGO, LINES, MOVE, NAME, SPRING, Slice, Typed, UNSEEN, W, Words, box, mix, paint, useGo } from "./kit";
export { DARK, LIGHT };

// "The bird": the logo come alive, as big as the page. The bird reads over your shoulder, across its red line. It knocks a wrong number
// loose, pecks the years back to the day of the case, and the right number comes. Then the view goes back, and it was the logo all along.
// It moves as birds do: a quick turn of the head, then still.
//
// The law is article 9 of BOE-A-1994-26003: five years since 6 March 2019, three years in February 2019.
export const T = { draft: 3, check: 4.1, hit: 5.15, compare: 6.9, peck: 7.95, lands: 9.75, match: 10.9, out: 13.1, name: 13.75, close: 17.2, end: 18 };
export const STILL = 11.9;
const PECKS = [2025, 2024, 2023, 2022, 2021, 2020, 2019].map((year, i, all) => ({ year, at: T.peck + (T.lands - T.peck) * (i / (all.length - 1)) ** 0.9 }));

// The poses of the head: from when on, how far it is turned, and how far it is moved, in the units of the logo.
const POSES: [number, number, number, number][] = [
  [0, 0, 0, 0], [0.5, -7, 0, -4], [1.1, 1, 4, 0], [1.75, 8, 6, 6], [2.4, 2, 0, 0], [3.35, -13, -6, -4], [3.95, 5, 5, 2], [5.6, -4, -8, -4], [6.3, -15, -8, -4], [7, 2, 0, 0],
  [10.2, -9, -4, -4], [10.95, 9, 4, 6], [11.15, -2, 0, -2], [11.4, 9, 4, 6], [11.6, 0, 0, 0], [12.4, -8, 0, -2], [12.95, 0, 0, 0], [15.1, -9, 0, 0], [15.8, 0, 0, 0],
];
const LOOKS: [number, number, number][] = [[0, 0, 0], [0.45, 5, -6], [1.05, 7, -1], [1.7, 7, 5], [2.4, 0, 0], [3.2, 6, 0], [5.6, 6, 3], [6.35, -5, -4], [7, 6, 0], [10.1, 6, 6], [11.6, 0, 0], [12.4, -5, -3], [12.95, 0, 0], [15.1, 6, -3], [15.8, 0, 0]];
const BLINKS = [0.85, 2.55, 3.6, 5.85, 6.7, 10.45, 12.2, 14.6, 15.45, 16.6];
const NEAR = { scale: 2.35, x: -150, y: -110 }, FAR = { scale: LOGO.scale, x: LOGO.left, y: LOGO.top };
const X = 650; // where the words start, just past the beak

export function Film({ dark, logo, plain }: { dark: boolean; logo: string; plain?: boolean }) {
  const { now, go, ring } = useGo();
  const c = dark ? DARK : LIGHT;
  const wall = plain ? c : dark ? { ground: BRAND.green, ink: BRAND.pale, soft: "#9DB5AA" } : { ground: BRAND.pink, ink: BRAND.green, soft: "#48665E" };

  // How far back the viewer stands: 0 with the bird, 1 when it is the logo.
  const far = go(T.out, 0.95, MOVE) - go(T.close, 0.75, MOVE);
  const view = { scale: mix(NEAR.scale, FAR.scale, far), x: mix(NEAR.x, FAR.x, far), y: mix(NEAR.y, FAR.y, far) };
  const ground = `color-mix(in srgb, ${c.ground} ${far * 100}%, ${wall.ground})`, ink = `color-mix(in srgb, ${c.ink} ${far * 100}%, ${wall.ink})`;

  const pose = POSES.reduce((at, [from, turn, dx, dy]) => { const k = go(from, 0.2); return at.map((v, i) => mix(v, [turn, dx, dy][i], k)); }, [0, 0, 0]);
  const look = LOOKS.reduce((at, [from, dx, dy]) => { const k = go(from, 0.12); return at.map((v, i) => mix(v, [dx, dy][i], k)); }, [0, 0]);
  // A peck: back a little, forward hard, back again.
  const peck = (at: number, quick: number) => -0.6 * go(at - 0.24 * quick, 0.14 * quick, MOVE) + 1.6 * go(at - 0.07, 0.07, FALL) - go(at + 0.04, 0.22 * quick);
  const force = peck(T.hit, 1.5) * 1.25 + PECKS.reduce((all, { at }) => all + peck(at, 0.8) * 0.75, 0);
  const turn = `translate(${pose[1] + force * 26} ${pose[2] + force * 3}) rotate(${pose[0] + force * 9} 165 300)`;
  const shut = Math.max(...BLINKS.map((at) => Math.max(0, 1 - Math.abs(now - at) / 0.07)), 0);
  const cross = go(T.hit + 0.35, 0.15) - go(T.lands + 0.2, 0.2); // eyes narrow at a wrong date

  const done = PECKS.filter(({ at }) => now >= at).length;
  const last = done ? PECKS[done - 1].at : T.peck;
  const flip = done ? go(last, 0.16, ARRIVE) : 1;
  const yearNow = (i: number) => (i === 0 ? "2026" : i === PECKS.length ? "Feb 2019" : String(PECKS[i - 1].year));
  const yearSize = (i: number) => (i === PECKS.length ? 198 : 240);
  const down = go(T.compare, 0.5, MOVE); // the answer makes room for the year
  const drop = Math.max(0, now - T.lands - 0.05); // the wrong number falls
  const loose = go(T.hit, 0.1) * -17 + ring(T.hit, 24, 5) * 13;
  const gone = go(T.out - 0.25, 0.25, LEAVE);
  const back = now >= T.end - 0.45;
  const jolt = ring(T.hit, 50, 9) * 14 + ring(last, 60, 16) * (done ? 7 : 0);

  return (
    <AbsoluteFill data-colors="" style={{ background: ground, color: wall.ink, fontFamily: "Besley", fontVariantLigatures: "none", overflow: "hidden" }}>
      {now < T.draft && ["I rented in", "February 2019.", "How long", "can I stay?"].map((words, i) => <Words key={words} x={X} base={[215, 350, 590, 725][i]} size={114} to={T.draft}>{words}</Words>)}
      {back && ["I rented in", "February 2019.", "How long", "can I stay?"].map((words, i) => <Words key={words} x={X} base={[215, 350, 590, 725][i]} size={114} from={T.end - 0.45}>{words}</Words>)}

      {now >= T.draft && now < T.out && (
        <AbsoluteFill style={{ transform: `translate(${jolt + gone * -1100}px, 0)` }}>
          <Words x={X} base={210} size={64} weight={700} color={wall.soft} from={T.draft} to={T.hit + 0.05}>Draft answer</Words>
          <Words x={X} base={210} size={92} from={T.hit + 0.1} to={T.compare}>Wrong date</Words>
          <Words x={X} base={210} size={74} from={T.match}>QUOTATIONS MATCH</Words>

          <div style={{ ...box(0, 0, 1, 1), transform: `translate(0, ${down * 262}px)` }}>
            <Words x={X + 0.914 * 240} base={550} size={240} from={T.draft + 0.12}>years</Words>
            {now >= T.draft + 0.1 && drop < 0.8 && (
              <div style={{ ...box(X, 550 - 240 * 1.0125, 150, 288), fontSize: 240, fontWeight: 800, lineHeight: 1.2, color: now >= T.hit ? c.red : undefined, transformOrigin: "12% 78%", clipPath: now < T.draft + 0.7 ? "inset(0 -40px 0 -40px)" : undefined, transform: `translate(${drop * -60}px, ${drop * drop * 2600}px) rotate(${loose - drop * 150}deg)` }}>
                <div style={{ transform: `translateY(${(1 - go(T.draft + 0.12, 0.55)) * 312}px)` }}>5</div>
              </div>
            )}
            {now >= T.lands + 0.34 && <div style={{ ...box(X, 550 - 240 * 1.0125, 150, 288), fontSize: 240, fontWeight: 800, lineHeight: 1.2, transform: `translateY(${(1 - go(T.lands + 0.34, 0.45, SPRING)) * 330}px)` }}>3</div>}
          </div>

          <Typed x={X} base={760} from={T.check} done={T.hit} to={T.compare}>$ fazan check</Typed>
          <Typed x={X} base={196} size={46} from={T.compare + 0.05} done={T.lands} to={T.match}>$ fazan compare BOE-A-1994-26003 9</Typed>
          {now >= T.compare + 0.3 && (
            <div style={{ ...box(X - 10, 262, 1040, 290), overflow: "hidden" }}>
              {[done - 1, done].map((i) => i >= 0 && (i === done || flip < 1) && (
                <div key={i} style={{ position: "absolute", left: 10, top: 500 - 262 - yearSize(i) * 1.0125, fontSize: yearSize(i), fontWeight: 800, lineHeight: 1.2, whiteSpace: "nowrap", transform: `translateY(${i === done ? (done ? (flip - 1) * 290 : (1 - go(T.compare + 0.3, 0.45)) * 290) : flip * 290}px)` }}>{yearNow(i)}</div>
              ))}
            </div>
          )}
        </AbsoluteFill>
      )}

      <svg viewBox={`0 0 ${W} ${H}`} style={box(0, 0, W, H)}>
        <g transform={`translate(${view.x} ${view.y}) scale(${view.scale})`}>
          {far > 0 && <path d="M6 82.5H276V429.5H6ZM21 97.5V414.5H261V97.5Z" fill={ink} fillRule="evenodd" opacity={Math.min(1, far * 1.5)} />}
          <rect x={288} y={mix(-20, 6, far)} width={18} height={mix(480, 500, far)} fill={c.red} />
          {/* Its rim keeps the beak clear of the line, as in the logo. */}
          <path d={HEAD} transform={turn} fill={ground} stroke={ground} strokeWidth={19} strokeLinejoin="round" />
          <path d={`M30.2 414.5Q44 366.6 65.1 343.4Q153.4 384.3 251.3 371Q256.2 370.2 ${mix(261, 263, Math.min(1, far * 3))} 369.1V${mix(431, 429, far)}H26Z`} fill={ink} />
          <g transform={turn}>
            <path d={HEAD} fill={ink} /><path d={FACE} fill={c.red} />
            <ellipse cx={EYE.x + look[0]} cy={EYE.y + look[1] * 0.8} rx={EYE.r} ry={EYE.r * Math.max(0.12, 1 - shut) * (1 - cross * 0.45)} fill={`color-mix(in srgb, ${c.ground} ${far * 100}%, ${BRAND.pale})`} />
          </g>
          {[512, 512, 512, 512, 512, 440].map((right, i) => {
            const k = go(T.out + 0.45 + i * 0.05, 0.5) - go(T.close - 0.05, 0.3, LEAVE);
            return k > 0 && <rect key={i} x={342.6} y={82.5 + i * 63} width={(right - 342.6) * k} height={32} fill={ink} />;
          })}
        </g>
      </svg>
      {now >= T.name && now < T.close + 0.3 && (
        <div style={{ ...box(LOGO.left, LOGO.top, LOGO.width, 512 * LOGO.scale), opacity: Math.max(UNSEEN, go(T.name, 0.3) - go(T.close - 0.1, 0.2)), transform: `translateX(${(1 - go(T.name, 0.6)) * -60}px)` }}><Slice svg={paint(logo, c)} left={LINES} right={NAME} /></div>
      )}
      <AbsoluteFill style={{ color: c.ink }}><Install from={T.name + 0.35} to={T.close} rim={c.ground} /></AbsoluteFill>
    </AbsoluteFill>
  );
}
