import type { CSSProperties, ReactNode } from "react";
import { AbsoluteFill } from "remotion";
import { ARRIVE, Agents, BRAND, DARK, H, Install, LIGHT, Logo, MOVE, REST, UNSEEN, W, box, mix, paint, useGo } from "./kit";
export { DARK, LIGHT };

// "Real screen": one session, as it looks in a terminal. The camera goes to what matters. The lines of `fazan` are its own, from a made-up
// case with the date 10 February 2019; only file paths, and the words of the law around the ones that count, are left out ("…").
export const T = { ask: 0, draft: 3, check: 4.9, blocked: 5.75, why: 6.9, compare: 9.2, law: 10.1, edit: 13, recheck: 15.1, match: 15.95, out: 18.2, logo: 18.9, close: 22.3, end: 23.1 };
export const STILL = 11.8;

// Where the camera looks: from when on, the height of the middle of the picture, and how close it is. The left edge of the text stays put. The session is laid out at 1680 across.
const SHOTS: [number, number, number][] = [
  [0, 222, 1.4], [T.draft - 0.2, 400, 1.2], [T.check - 0.3, 620, 1.45], [T.blocked - 0.05, 700, 2.6], [T.why, 760, 1.03],
  [T.compare - 0.35, 1010, 1.03], [T.law + 0.15, 1090, 1.12], [T.edit - 0.3, 1400, 1.07], [T.recheck - 0.25, 1620, 1.3], [T.match - 0.05, 1690, 1.64],
];
const X = 96;

/** One line of the session. It is there at once, as in a terminal; a command is typed. */
function Row({ y, from, typed, size = 42, style, children }: { y: number; from: number; typed?: number; size?: number; style?: CSSProperties; children: ReactNode }) {
  const { now } = useGo();
  if (now < from) return null;
  const words = typed && typeof children === "string" ? children.slice(0, Math.floor((now - from) * 45)) : children;
  return (
    <div style={{ position: "absolute", left: X, top: y, fontSize: size, lineHeight: 1.5, whiteSpace: "pre", ...style }}>
      {words}
      {typed && now < typed && <span style={{ display: "inline-block", width: size * 0.55, height: size * 1.05, verticalAlign: size * -0.2, background: "currentColor" }} />}
    </div>
  );
}

/** A band behind a line, drawn from left to right. */
const Band = ({ y, h, w, color, k }: { y: number; h: number; w: number; color: string; k: number }) => (k > 0 ? <div style={{ ...box(X - 28, y, w, h), background: color, borderRadius: 10, clipPath: `inset(0 ${(1 - k) * 100}% 0 0)` }} /> : null);

export function Film({ dark, logo }: { dark: boolean; logo: string }) {
  const { now, go } = useGo();
  const c = dark ? DARK : LIGHT;
  const desk = dark ? c.ground : BRAND.pink, wall = BRAND.green, text = BRAND.pale, soft = "#9DB5AA";
  const view = SHOTS.reduce((at, [from, ...to]) => { const k = from ? go(from, from === T.blocked - 0.05 ? 0.4 : 0.75, MOVE) : 1; return at.map((v, i) => mix(v, to[i], k)); }, [0, 1]);
  const out = go(T.out, 0.6, MOVE), again = go(T.end - 0.5, 0.5, ARRIVE);
  const back = now >= T.end - 0.5;
  const [cy, near] = back ? SHOTS[0].slice(1) : view;
  const cx = X - 28 + (W / 2 - 92) / near;
  const mono: CSSProperties = { fontFamily: "'JetBrains Mono'", fontWeight: 600 };
  const hot = (words: string, k: number) => <span style={{ position: "relative", display: "inline-block" }}><span style={{ position: "absolute", left: -6, right: -2, top: 2, bottom: 2, background: BRAND.pink, borderRadius: 8, clipPath: `inset(0 ${(1 - k) * 100}% 0 0)` }} /><span style={{ position: "relative", color: k > 0.5 ? BRAND.green : undefined }}>{words}</span></span>;
  // The cursor after the last line. It becomes the line of the logo.
  const cursor = go(T.out + 0.15, 0.65, MOVE) - go(T.close + 0.35, 0.3, MOVE);

  return (
    <AbsoluteFill data-colors="" style={{ background: c.ground, color: text, overflow: "hidden" }}>
      {(out < 1 || back) && (
        <AbsoluteFill style={{ background: desk, transform: `translateY(${back ? (1 - again) * H : -out * H}px)` }}>
          <div style={{ ...box(40, 40, W - 80, H + 40), background: wall, borderRadius: 32, overflow: "hidden" }}>
            {/* Laid out at twice its size, so that it stays sharp when the camera is close. */}
            <div style={{ position: "absolute", left: 0, top: 0, width: 1, height: 1, transformOrigin: "0 0", transform: `translate(${W / 2 - 40 - cx * near}px, ${H / 2 - 40 - cy * near}px) scale(${near / 2.6})` }}>
              <div style={{ zoom: 2.6, position: "relative", width: W, height: 2000, ...mono }}>
                <div style={{ ...box(X - 28, 72, 1040, 300), background: BRAND.pink, borderRadius: 28 }} />
                <div style={{ ...box(X + 16, 92, 1000, 270), fontFamily: "Besley", fontVariantLigatures: "none", fontWeight: 800, fontSize: 64, lineHeight: "86px", color: BRAND.green, whiteSpace: "nowrap" }}>
                  {["I rented in February 2019.", "I can stay 5 years, right?", "My landlord says 3."].map((words, i) => <div key={words} style={{ opacity: i && !(now >= i * 0.75 && !back) ? UNSEEN : 1 }}>{words}</div>)}
                </div>
                {!back && <>
                  <Row y={404} from={T.draft} style={{ color: soft }}>Draft</Row>
                  <Row y={404} from={T.draft + 0.15} style={{ left: X + 170 }}>Your landlord is wrong.</Row>
                  <Row y={466} from={T.draft + 0.4} style={{ left: X + 170 }}>“… una duración mínima de cinco años”</Row>

                  <Row y={590} from={T.check} typed={T.blocked}>$ fazan check</Row>
                  <Band y={670} h={92} w={940} color={c.red} k={go(T.blocked, 0.3, MOVE)} />
                  <Row y={685} from={T.blocked + 0.08}>BLOCKED: 1 to correct in answer.md</Row>
                  <Row y={788} from={T.why - 0.1} size={40}>the quoted wording is the one of {hot("20261226", go(T.why + 0.75, 0.3, MOVE))}, not of {hot("20190210", go(T.why + 1.15, 0.3, MOVE))}</Row>

                  <Row y={920} from={T.compare} typed={T.law}>$ fazan compare BOE-A-1994-26003 9</Row>
                  <Row y={1010} from={T.law} style={{ color: soft }}>--- signed 2019-02-10</Row>
                  <Row y={1072} from={T.law}>… una duración mínima de {hot("tres años", go(T.law + 1.3, 0.35, MOVE))}, …</Row>
                  <Row y={1160} from={T.law + 0.1} style={{ color: soft }}>--- today 2026-12-26</Row>
                  <Row y={1222} from={T.law + 0.1}>… una duración mínima de cinco años, …</Row>

                  <Row y={1330} from={T.edit} style={{ color: soft }}>answer.md</Row>
                  {now >= T.edit && <Agents x={X + 262} y={1330} size={56} rim={wall} />}
                  <Band y={1400} h={76} w={1400} color="#6B2A2C" k={go(T.edit + 0.15, 0.3, MOVE)} />
                  <Row y={1407} from={T.edit + 0.2}>- wrong. “… una duración mínima de cinco años”</Row>
                  <Band y={1484} h={76} w={1400} color="#2F7A5B" k={go(T.edit + 0.7, 0.3, MOVE)} />
                  <Row y={1491} from={T.edit + 0.75}>+ right. “… una duración mínima de tres años”</Row>

                  <Row y={1610} from={T.recheck} typed={T.match}>$ fazan check</Row>
                  <Band y={1690} h={92} w={926} color={BRAND.pale} k={go(T.match, 0.3, MOVE)} />
                  <Row y={1705} from={T.match + 0.08} style={{ color: BRAND.green }}>QUOTATIONS MATCH: 2 in answer.md</Row>
                </>}
              </div>
            </div>
          </div>
        </AbsoluteFill>
      )}
      {now >= T.out && !back && <div style={{ ...box(0, 0, 1, 1), transformOrigin: "0 0", background: c.red, transform: `translate(${mix(W / 2 - 14, REST.x, cursor)}px, ${mix(H + 20, REST.y, cursor)}px) scale(${mix(28, REST.w, cursor)}, ${mix(60, REST.h, cursor)})` }} />}
      <AbsoluteFill style={{ color: c.ink, fontFamily: "Besley", fontVariantLigatures: "none", zIndex: back ? -1 : undefined }}>
        <Logo svg={paint(logo, c)} ground={c.ground} from={T.logo} to={T.close} />
        <Install from={T.logo + 0.4} to={T.close + 0.15} rim={c.ground} />
      </AbsoluteFill>
    </AbsoluteFill>
  );
}
