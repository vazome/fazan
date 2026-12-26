import type { ReactNode } from "react";
import { AbsoluteFill, Img } from "remotion";
import { FLAGS } from "../places";
import { ARRIVE, BRAND, DARK, FALL, H, Install, LEAVE, LIGHT, LOGO, MOVE, SPRING, Typed, UNSEEN, W, Words, box, mix, paint, useGo } from "./kit";
export { DARK, LIGHT };

// "Date stamp": the stamp on every desk where papers are filed. It stands on the wrong date, today. Fazan turns its wheels back to the
// day of the case, and the answer changes with them. Every scene ends with a stamp coming down.
//
// The law is article 9 of BOE-A-1994-26003: five years since 6 March 2019, three years in February 2019.
export const T = { first: 2.7, check: 4.3, blocked: 5.35, close: 7, turn: 7.75, lands: 10.35, stamp: 11.7, match: 12.9, motto: 14.9, logo: 18, shut: 21.4, end: 22.2 };
export const STILL = 13.7;

type Paint = { desk: string; paper: string; text: string; soft: string; body: string; knob: string; dark: string; band: string; digit: string; print: string };

/** A sheet of paper that slides over the one before. */
function Sheet({ from, to, p, children }: { from: number; to: number; p: Paint; children: ReactNode }) {
  const { now, go } = useGo();
  if (now < from || now >= to) return null;
  const k = from ? go(from, 0.55) : 1;
  return (
    <div style={{ ...box(56, 56, W - 112, H), background: p.paper, color: p.text, overflow: "hidden", transform: `translateY(${(1 - k) * 940}px) rotate(${(1 - k) * -5}deg)`, transformOrigin: "0 100%" }}>
      <div style={box(-56, -56, W, H)}>{children}</div>
    </div>
  );
}

/** What a stamp leaves: words in a double frame, a little askew. It is there from the moment the stamp lifts. */
const Print = ({ x, y, w, h, turn, color, children }: { x: number; y: number; w: number; h: number; turn: number; color: string; children: ReactNode }) => (
  <div style={{ ...box(x, y, w, h), color, border: `14px solid ${color}`, borderRadius: 26, transform: `rotate(${turn}deg)` }}>
    <div style={{ ...box(8, 8, w - 44, h - 44), border: `4px solid ${color}`, borderRadius: 12 }} />
    {children}
  </div>
);

/** The stamp, seen from the front. `at` is when it hits. It comes from above and goes back there. */
function Stamp({ at, x, foot, wide, p, label }: { at: number; x: number; foot: number; wide: number; p: Paint; label: ReactNode }) {
  const { now, go } = useGo();
  if (now < at - 0.5 || now > at + 0.75) return null;
  const down = go(at - 0.3, 0.3, FALL), up = go(at + 0.16, 0.5, MOVE);
  const y = (down - 1) * 1150 - up * 1150 + Math.sin(Math.min(1, Math.max(0, (now - at) / 0.16)) * Math.PI) * 10;
  const w = wide;
  return (
    <div style={{ ...box(x - w / 2, foot - 760, w, 760), transform: `translateY(${y}px)` }}>
      <div style={box(w / 2 - 105, 0, 210, 190, { background: p.knob, borderRadius: "105px 105px 60px 60px" })} />
      <div style={box(w / 2 - 44, 180, 88, 150, { background: p.dark })} />
      <div style={box(40, 310, w - 80, 380, { background: p.body, borderRadius: "46px 46px 0 0" })} />
      <div style={box(92, 372, w - 184, 200, { background: p.band, borderRadius: 14, color: p.digit, fontSize: Math.min(108, wide * 0.115), fontWeight: 800, lineHeight: "196px", textAlign: "center", whiteSpace: "nowrap" })}>{label}</div>
      <div style={box(0, 670, w, 90, { background: p.dark, borderRadius: "14px 14px 0 0" })} />
    </div>
  );
}

const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
const WHEEL = { top: 96, height: 560, size: 196, radius: 300, step: 0.62 };

/** One wheel of the stamp, seen from the front: its rows lie on a drum, so they get flatter towards the edges. */
function Wheel({ x, w, place, row, blur, p, hot = 0 }: { x: number; w: number; place: number; row: (i: number) => string; blur?: string; p: Paint; hot?: number }) {
  const near = Math.round(place);
  return (
    <div style={{ ...box(x, WHEEL.top, w, WHEEL.height), background: p.band, borderRadius: 18, overflow: "hidden" }}>
      {hot > 0 && <div style={box(0, 0, w, WHEEL.height, { background: p.print, opacity: hot })} />}
      <div style={{ ...box(0, 0, w, WHEEL.height), filter: blur }}>
        {[-3, -2, -1, 0, 1, 2, 3].map((d) => {
          const i = near + d, a = (i - place) * WHEEL.step;
          if (Math.abs(a) > 1.45) return null;
          const lit = Math.cos(a) ** 1.6;
          return (
            <div key={i} style={{ ...box(0, WHEEL.height / 2 - WHEEL.size * 0.6, w, WHEEL.size * 1.2), fontSize: WHEEL.size, fontWeight: 800, lineHeight: 1.2, textAlign: "center", whiteSpace: "nowrap", color: `color-mix(in srgb, ${hot > 0.5 ? p.band : p.digit} ${20 + lit * 80}%, ${hot > 0.5 ? p.print : p.band})`, transform: `translateY(${Math.sin(a) * WHEEL.radius}px) scaleY(${Math.cos(a)})` }}>{row(i)}</div>
          );
        })}
      </div>
    </div>
  );
}

/** The wheels, close by. December 2026 is month 95 when January 2019 is month 0; the case is in February 2019, month 1. */
function Wheels({ p }: { p: Paint }) {
  const { now, go } = useGo();
  const path = (k: number) => { const s = Math.min(1, Math.max(0, k)); return s < 0.5 ? 4 * s ** 3 : 1 - (2 - 2 * s) ** 3.4 / 2; };
  const back = (when: number) => 95 - 94 * path((when - T.turn) / (T.lands - T.turn - 0.12));
  const place = back(now);
  const speed = Math.abs(back(now + 1 / 120) - back(now - 1 / 120)) * WHEEL.step * WHEEL.radius;
  // The year turns over in the last month, like the wheels of a counter.
  const year = place >= 95 ? 2026 : 2019 + (Math.floor(place / 12) + (place % 12 > 11 ? place % 12 - 11 : 0));
  const answer = place > 2 ? 0 : go(T.lands - 0.12, 0.45, SPRING);
  const hot = go(T.lands + 0.1, 0.35, MOVE);
  return (
    <>
      <svg width="0" height="0" style={{ position: "absolute" }}><filter id="spin" x="0" y="-20%" width="100%" height="140%" colorInterpolationFilters="sRGB"><feGaussianBlur stdDeviation={`0 ${speed / 3}`} /></filter></svg>
      <Wheel x={76} w={640} place={-place} row={(i) => MONTHS[(((-i) % 12) + 12) % 12]} blur={speed > 2 ? "url(#spin)" : undefined} p={p} />
      <Wheel x={740} w={580} place={-year} row={(i) => String(-i)} p={p} />
      <Wheel x={1344} w={260} place={answer} row={(i) => (i === 1 ? "3" : i > 1 ? "1" : i === 0 ? "5" : "7")} p={p} hot={hot} />
    </>
  );
}

export function Film({ dark, logo }: { dark: boolean; logo: string }) {
  const { now, go, ring } = useGo();
  const c = dark ? DARK : LIGHT;
  const p: Paint = dark
    ? { desk: c.ground, paper: BRAND.green, text: BRAND.pale, soft: "#9DB5AA", body: BRAND.pink, knob: c.red, dark: "#C98F96", band: BRAND.pale, digit: BRAND.green, print: c.red }
    : { desk: BRAND.pink, paper: BRAND.pale, text: BRAND.green, soft: "#48665E", body: BRAND.green, knob: c.red, dark: "#0A241E", band: BRAND.pale, digit: BRAND.green, print: c.red };
  const mark = dark ? BRAND.pink : c.red; // the ink on the paper
  // Every stamp shakes the desk.
  const knock = [T.first, T.blocked, T.stamp, T.logo].reduce((all, at) => all + ring(at, 46, 11), 0);
  const zoom = now >= T.close && now < T.stamp - 0.3;
  const inside = go(T.close, 0.5, MOVE);
  const small = { fontSize: 74, fontWeight: 700, lineHeight: 1.2, textAlign: "center" as const, whiteSpace: "nowrap" as const };

  return (
    <AbsoluteFill data-colors="" style={{ background: p.desk, color: p.text, fontFamily: "Besley", fontVariantLigatures: "none", overflow: "hidden" }}>
      <AbsoluteFill style={{ transform: `translateY(${knock * 13}px)` }}>
        <Sheet from={0} to={T.stamp - 0.2} p={p}>
          <Words x={130} base={236} size={96}>I rented in February 2019.</Words>
          <Words x={130} base={366} size={96}>How long can I stay?</Words>
          {now >= T.first && (
            <Print x={930} y={456} w={620} h={360} turn={-4} color={mark}>
              <div style={{ ...box(0, 48, 592, 90), ...small }}>DEC 2026</div>
              <div style={{ ...box(0, 122, 592, 190), fontSize: 126, fontWeight: 800, lineHeight: "170px", textAlign: "center", whiteSpace: "nowrap" }}>5 years</div>
            </Print>
          )}
          <Typed x={130} base={640} from={T.check} done={T.blocked}>$ fazan check</Typed>
          {now >= T.blocked && <div style={{ ...box(108, 470, 1450, 270), background: c.red, color: BRAND.pale, borderRadius: 26, transform: "rotate(-5deg)" }}>
            <div style={{ ...box(14, 14, 1422, 242), border: `5px solid ${BRAND.pale}`, borderRadius: 14 }} />
            <div style={{ ...box(0, 0, 1450, 270), fontSize: 160, fontWeight: 800, lineHeight: "262px", textAlign: "center", whiteSpace: "nowrap" }}>WRONG DATE</div>
          </div>}
        </Sheet>
        <Stamp at={T.first} x={1240} foot={840} wide={640} p={p} label="DEC 2026" />
        <Stamp at={T.blocked} x={840} foot={760} wide={1500} p={p} label="WRONG DATE" />

        {zoom && (
          <AbsoluteFill style={{ background: p.body, clipPath: inside < 1 ? `inset(0 0 ${(1 - inside) * 100}% 0)` : undefined, color: dark ? BRAND.green : BRAND.pale, transform: `translateY(${go(T.stamp - 0.75, 0.42, FALL) * -940}px)` }}>
            <Wheels p={p} />
            <Typed x={84} base={792} size={50} from={T.close + 0.35} done={T.lands}>$ fazan compare BOE-A-1994-26003 9</Typed>
            <div style={{ ...box(1344, 706, 260, 110), fontSize: 80, fontWeight: 800, lineHeight: 1.2, textAlign: "center" }}>years</div>
          </AbsoluteFill>
        )}

        {/* The paper under the wheels: the answer that stays. */}
        <Sheet from={T.stamp - 0.75} to={T.logo - 0.1} p={p}>
          {now >= T.stamp && now < T.motto + 0.1 && (
            <div style={{ ...box(0, 0, W, H), transform: `translateY(${go(T.motto - 0.3, 0.4, LEAVE) * -960}px)` }}>
              <Print x={300} y={96} w={1080} h={530} turn={-3} color={mark}>
                <div style={{ ...box(0, 44, 1052, 130), fontSize: 104, fontWeight: 700, lineHeight: 1.2, textAlign: "center", whiteSpace: "nowrap" }}>FEB 2019</div>
                <div style={{ ...box(0, 146, 1052, 300), fontSize: 246, fontWeight: 800, lineHeight: 1.2, textAlign: "center", whiteSpace: "nowrap" }}>3 years</div>
              </Print>
              <Words x={300} base={752} size={66} from={T.match}>QUOTATIONS MATCH</Words>
              <Words x={300} base={836} size={56} weight={700} color={p.soft} from={T.match + 0.12}>“tres años”, boe.es</Words>
            </div>
          )}
          {now >= T.motto && (
            <>
              <Words x={130} base={290} size={136} from={T.motto}>The law of the day</Words>
              <Words x={130} base={466} size={136} from={T.motto + 0.1}>that counts.</Words>
              {FLAGS.slice(-9).map((flag, i) => {
                const k = go(T.motto + 0.35 + i * 0.06, 0.4, SPRING);
                return k > 0 && <Img key={flag} src={flag} style={{ ...box(130 + i * 160, 600, 140, 93), objectFit: "cover", transform: `scale(${mix(1.6, 1, k)})`, opacity: Math.min(1, k * 2), outline: `3px solid ${p.desk}`, outlineOffset: -3 }} />;
              })}
            </>
          )}
        </Sheet>
        <Stamp at={T.stamp} x={840} foot={650} wide={1180} p={p} label="FEB 2019" />

        {/* The last sheet is the page itself, and the stamp leaves the logo. */}
        {now >= T.logo - 0.6 && now < T.end - 0.5 && <AbsoluteFill style={{ background: c.ground, color: c.ink, transform: `translateY(${(1 - go(T.logo - 0.6, 0.45)) * 960}px)` }}>
          {now >= T.logo && <div style={{ ...box(LOGO.left, LOGO.top, LOGO.width, 512 * LOGO.scale) }} dangerouslySetInnerHTML={{ __html: paint(logo, c) }} />}
          <Install from={T.logo + 0.6} to={T.end - 0.5} rim={c.ground} />
        </AbsoluteFill>}
        <Stamp at={T.logo} x={840} foot={530} wide={1240} p={p} label="Fazan" />
        {now >= T.end - 0.55 && <AbsoluteFill style={{ background: p.desk, transform: `translateY(${(1 - go(T.end - 0.55, 0.5, ARRIVE)) * 960}px)` }}><div style={{ ...box(56, 56, W - 112, H), background: p.paper }}><div style={box(-56, -56, W, H)}><Words x={130} base={236} size={96}>I rented in February 2019.</Words><Words x={130} base={366} size={96}>How long can I stay?</Words></div></div></AbsoluteFill>}
      </AbsoluteFill>
      <div style={{ ...box(0, 0, 1, 1), opacity: UNSEEN }} />
    </AbsoluteFill>
  );
}
