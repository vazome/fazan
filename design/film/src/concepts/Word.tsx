import { AbsoluteFill } from "remotion";
import { DARK, Install, LEAVE, LIGHT, Logo, MOVE, Words, Typed, UNSEEN, H, REST, W, box, mix, paint, useGo } from "./kit";
export { DARK, LIGHT };

// "One word": a sentence of the law, as big as it goes, runs through the red line of the logo and is checked there word by word.
// A wrong number does not get through. The line bends, the words behind it pile up, and the page turns red from the line on.
//
// The sentence is article 9(1) of Directive 2011/83/EU, as `fazan compare 32011L0083 9` prints it. It says 14 days.
export const T = { run: 1.9, stop: 4.55, blocked: 4.75, law: 7.1, fix: 8, on: 8.75, out: 11.15, match: 11.2, logo: 13.7, close: 17.2, end: 18 };
export const STILL = 6.6;

const SIZE = 250, BASE = 540, LINE_X = 860, GAP = 34;
// Each word with the space after it, in Besley 800 without ligatures, in parts of the size.
const SAID: [string, number][] = [
  ["“the", 2.6695], ["consumer", 5.778], ["shall", 3.029], ["have", 2.913], ["a", 0.959], ["period", 3.943], ["of", 1.368], ["30", 1.5515], ["days", 2.8565],
  ["to", 1.376], ["withdraw", 5.636], ["from", 3.0105], ["a", 0.959], ["distance", 5.036], ["or", 1.5225], ["off-premises", 7.3415], ["contract,", 5.3165],
  ["without", 4.577], ["giving", 3.8335], ["any", 2.367], ["reason”", 4.367],
];
const WRONG = 7, RIGHT = 1.504;
const starts = SAID.reduce<number[]>((all, [, w]) => [...all, all[all.length - 1] + w * SIZE], [0]);

export function Film({ dark, logo }: { dark: boolean; logo: string }) {
  const { now, go, ring } = useGo();
  const c = dark ? DARK : LIGHT;
  const soft = dark ? "#5F7A70" : "#93A8A1"; // not checked yet

  // How much of the sentence is through. It goes word by word, each with a small stop at the line, as a finger under the text would.
  const beat = (T.stop - T.run - 0.55) / WRONG;
  let through = -900 + go(T.run, 0.6) * 900;
  for (let i = 0; i < WRONG; i++) through += (starts[i + 1] - starts[i]) * go(T.run + 0.5 + i * beat, beat * 0.92, MOVE);
  through += Math.max(0, go(T.stop - 0.06, 0.1, LEAVE)) * 70 - go(T.stop + 0.04, 0.5) * 70; // the wrong word knocks at the line, and is thrown back
  const fixed = go(T.fix, 0.4, MOVE);
  const total = starts[starts.length - 1] - starts[WRONG];
  through += go(T.on, T.out - T.on, MOVE) * (total + LINE_X + 260);
  const jam = go(T.stop, 0.28) - go(T.on - 0.1, 0.6, MOVE);
  const at = (i: number) => LINE_X + GAP + starts[i] - through - (i > WRONG ? fixed * (SAID[WRONG][1] - RIGHT) * SIZE : 0) - (i > WRONG ? jam * [0, 34, 118, 250, 430][Math.min(4, i - WRONG)] : 0);

  // The line. It bends like a string when it is hit, and it moves to its place in the logo.
  const place = go(T.logo - 0.55, 0.6, MOVE) - go(T.close + 0.35, 0.45, MOVE);
  const bend = -46 * ring(T.stop, 30, 5) + ring(T.on + 0.1, 30, 7) * 20;
  const x = mix(LINE_X, REST.x + REST.w / 2, place), wide = mix(16, REST.w, place), top = mix(-10, REST.y, place), foot = mix(H + 10, REST.y + REST.h, place);
  const first = now < T.run + 0.4 || now >= T.end - 0.5;
  const red = go(T.blocked, 0.4, MOVE) - go(T.fix + 0.1, 0.5, MOVE);
  const back = now >= T.end - 0.45;

  const text = (color: string, wrong?: string) => SAID.map(([word], i) => {
    const left = at(i);
    if (left > W + 100 || left < -SAID[i][1] * SIZE - 60) return null;
    return (
      <div key={i} style={{ position: "absolute", left: 0, top: BASE - SIZE * 1.0125, fontSize: SIZE, fontWeight: 800, lineHeight: 1.2, whiteSpace: "nowrap", color: i === WRONG && wrong ? wrong : color, transform: `translateX(${left}px)` }}>
        {i !== WRONG ? word : (
          <div style={{ position: "relative", height: SIZE * 1.2, width: 420, clipPath: fixed > 0 && fixed < 1 ? "inset(12% 0 8% 0)" : undefined }}>
            {fixed < 1 && <div style={{ position: "absolute", transform: `translateY(${fixed * SIZE * 1.1}px)` }}>30</div>}
            {fixed > 0 && <div style={{ position: "absolute", transform: `translateY(${(fixed - 1) * SIZE * 1.1}px)` }}>14</div>}
          </div>
        )}
      </div>
    );
  });

  const line = `M${x} ${top}Q${x + bend * 2} ${mix(BASE - 80, (top + foot) / 2, place)} ${x} ${foot}`;
  return (
    <AbsoluteFill data-colors="" style={{ background: c.ground, color: c.ink, fontFamily: "Besley", fontVariantLigatures: "none" }}>
      {/* The two sides of the line: what has been checked, and what has not. */}
      {now >= T.run && now < T.out + 0.2 && <AbsoluteFill style={{ clipPath: `inset(0 ${W - x - bend}px 0 0)` }}>{text(c.ink)}</AbsoluteFill>}
      {now >= T.run && now < T.out + 0.2 && <AbsoluteFill style={{ clipPath: `inset(0 0 0 ${x + bend}px)` }}>{text(soft)}</AbsoluteFill>}
      {red > 0 && (
        <AbsoluteFill style={{ clipPath: `inset(0 ${(1 - red) * (W - x)}px 0 ${x}px)`, background: c.red }}>
          {text(dark ? "#8C2422" : "#F0898A", c.pale)}
          <Words x={x + GAP + 6} base={228} size={122} color={c.pale} from={T.blocked + 0.1}>BLOCKED</Words>
          <Words x={x + GAP + 6} base={770} size={72} color={c.pale} from={T.blocked + 0.35} to={T.law}>Not word for word</Words>
          <Words x={x + GAP + 6} base={770} size={72} color={c.pale} from={T.law}>Article 9 says 14</Words>
        </AbsoluteFill>
      )}
      <Typed x={76} base={770} from={T.run + 0.5} done={T.blocked} to={T.on}>$ fazan check</Typed>

      {/* The first words stand on both sides of the line, and go behind it. */}
      {(first || back) && [0, 1].map((side) => (
        <AbsoluteFill key={side} style={{ clipPath: side ? `inset(0 0 0 ${x + 8}px)` : `inset(0 ${W - x + 8}px 0 0)` }}>
          <div style={{ ...box(0, 0, 1, 1), transform: `translateX(${(side ? -1 : 1) * 900 * (back ? 1 - go(T.end - 0.45, 0.45) : go(T.run - 0.1, 0.45, LEAVE))}px)` }}>
            {side ? <><Words x={LINE_X + GAP + 6} base={440} size={160}>quotes</Words><Words x={LINE_X + GAP + 6} base={622} size={160}>the law.</Words></> : <Words x={92} base={440} size={160}>Your AI</Words>}
          </div>
        </AbsoluteFill>
      ))}
      {now >= T.match && now < T.logo - 0.3 && (
        <>
          <AbsoluteFill style={{ clipPath: `inset(0 ${W - x + 8}px 0 0)` }}>
            <div style={{ ...box(0, 0, 1, 1), transform: `translateX(${(1 - go(T.match, 0.6) + go(T.logo - 0.6, 0.3, LEAVE)) * 900}px)` }}>
              <Words x={92} base={440} size={142}>Word</Words>
              <Words x={92} base={606} size={142}>for word.</Words>
            </div>
          </AbsoluteFill>
          <AbsoluteFill style={{ clipPath: `inset(0 0 0 ${x + 8}px)` }}>
            <div style={{ ...box(0, 0, 1, 1), transform: `translateX(${(go(T.match + 0.5, 0.6) - go(T.logo - 0.6, 0.3, LEAVE) - 1) * 900}px)` }}>
              <Words x={LINE_X + GAP + 6} base={414} size={57}>QUOTATIONS MATCH</Words>
              <Words x={LINE_X + GAP + 6} base={516} size={54} weight={700} color={c.soft}>Directive 2011/83/EU</Words>
              <Words x={LINE_X + GAP + 6} base={602} size={54} weight={700} color={c.soft}>Article 9</Words>
            </div>
          </AbsoluteFill>
        </>
      )}
      <Logo svg={paint(logo, c)} ground={c.ground} from={T.logo} to={T.close} />
      <Install from={T.logo + 0.4} to={T.close + 0.15} rim={c.ground} />
      <svg viewBox={`0 0 ${W} ${H}`} style={{ ...box(0, 0, W, H), opacity: now >= T.logo + 0.5 && now < T.close ? UNSEEN : 1 }}><path d={line} fill="none" stroke={c.red} strokeWidth={wide} /></svg>
    </AbsoluteFill>
  );
}
