import { Film as Bird } from "./Bird";
export { DARK, LIGHT, STILL, T } from "./Bird";

// The bird again, on the plain page of GitHub: no coloured box, only the bird, its line and the words.
export const Film = (props: { dark: boolean; logo: string }) => <Bird {...props} plain />;
