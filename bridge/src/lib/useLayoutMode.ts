import { useEffect, useState } from "react";

export type LayoutMode = "narrow" | "mid" | "wide";

const MID = "(min-width: 1024px)";
const WIDE = "(min-width: 1280px)";

function read(): LayoutMode {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return "narrow";
  return window.matchMedia(WIDE).matches ? "wide" : window.matchMedia(MID).matches ? "mid" : "narrow";
}

/** Screen width class the bridge dashboard lays itself out for: below 1024 px, 1024 to 1279 px, 1280 px and up. */
export function useLayoutMode(): LayoutMode {
  const [mode, setMode] = useState<LayoutMode>(read);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const lists = [window.matchMedia(MID), window.matchMedia(WIDE)];
    const update = () => setMode(read());
    lists.forEach((l) => l.addEventListener("change", update));
    return () => lists.forEach((l) => l.removeEventListener("change", update));
  }, []);
  return mode;
}
