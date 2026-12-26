import { Composition, registerRoot } from "remotion";
import logo from "../../../assets/logo.svg";
import { Film, T } from "./Film";

registerRoot(() => (
  <Composition
    id="Film"
    component={Film}
    defaultProps={{ dark: false, logo: "" }}
    calculateMetadata={async ({ props }) => ({ props: { ...props, logo: await (await fetch(logo)).text() } })}
    width={1680}
    height={900}
    fps={60}
    durationInFrames={Math.round(T.end * 60)}
  />
));
