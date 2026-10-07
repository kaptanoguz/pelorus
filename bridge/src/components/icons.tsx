// Line pictograms drawn in currentColor, so they follow the theme.
import type { SVGProps } from "react";

const base: SVGProps<SVGSVGElement> = {
  width: 22,
  height: 22,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.75,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
};

/** Ship server link up: two linked nodes. */
export const LinkIcon = () => (
  <svg {...base}>
    <rect x="3" y="9" width="6" height="6" />
    <rect x="15" y="9" width="6" height="6" />
    <path d="M9 12h6" />
  </svg>
);

/** Ship server link down: the link broken and struck through. */
export const LinkOffIcon = () => (
  <svg {...base}>
    <rect x="3" y="9" width="6" height="6" />
    <rect x="15" y="9" width="6" height="6" />
    <path d="M9 12h1.5M13.5 12H15" />
    <path d="M4 20L20 4" />
  </svg>
);

/** Office sync up. */
export const SyncIcon = () => (
  <svg {...base}>
    <path d="M20 8a8 8 0 0 0-14.5-2.5M4 4v4h4" />
    <path d="M4 16a8 8 0 0 0 14.5 2.5M20 20v-4h-4" />
  </svg>
);

/** Office sync offline: records queue on board. */
export const SyncOffIcon = () => (
  <svg {...base}>
    <path d="M20 8a8 8 0 0 0-14.5-2.5M4 4v4h4" />
    <path d="M4 16a8 8 0 0 0 14.5 2.5M20 20v-4h-4" />
    <path d="M3 21L21 3" />
  </svg>
);

/** Sync halted for manual inspection. */
export const HaltIcon = () => (
  <svg {...base}>
    <path d="M8 3h8l5 5v8l-5 5H8l-5-5V8z" />
    <path d="M12 8v5M12 16.5v.01" />
  </svg>
);
