// Line pictograms drawn in currentColor, so they follow the theme.
import type { ReactNode, SVGProps } from "react";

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

/** Tank: a vertical vessel with a level line. */
export const TankIcon = () => (
  <svg {...base}>
    <rect x="6" y="3" width="12" height="18" rx="3" />
    <path d="M6 12h12M10 16h4" />
  </svg>
);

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

type IconProps = { size?: number; className?: string };
const icon = (paths: ReactNode) =>
  function Icon({ size = 22, className }: IconProps) {
    return (
      <svg {...base} width={size} height={size} className={className}>
        {paths}
      </svg>
    );
  };

export const ClockIcon = icon(<><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>);
export const PinIcon = icon(<><path d="M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21z" /><circle cx="12" cy="9.5" r="2.5" /></>);
export const GaugeIcon = icon(<><path d="M4 16a8 8 0 1 1 16 0" /><path d="M12 16l4-5" /></>);
export const HeadingIcon = icon(<path d="M12 3l7 17-7-4-7 4z" />);
export const FlagIcon = icon(<><path d="M5 21V4" /><path d="M5 4h11l-2 4 2 4H5" /></>);
export const InboxIcon = icon(<><path d="M3 13h5l1.5 3h5L16 13h5" /><path d="M5 5h14l2 8v6H3v-6z" /></>);
export const BoltIcon = icon(<path d="M13 2L4 14h7l-1 8 9-12h-7z" />);
export const ChevronIcon = icon(<path d="M9 6l6 6-6 6" />);
export const CheckIcon = icon(<path d="M5 12.5l4.5 4.5L19 7.5" />);
export const DocIcon = icon(<><path d="M6 3h8l4 4v14H6z" /><path d="M14 3v4h4M9 12h6M9 16h6" /></>);
export const ListIcon = icon(<><rect x="4" y="3" width="16" height="18" rx="2" /><path d="M8 8h8M8 12h8M8 16h5" /></>);
export const EngineIcon = icon(<><path d="M6 9h10l2 2h2v6h-2l-2 2H8l-2-2H4v-6h2z" /><path d="M9 9V6h4v3" /></>);
export const PilotIcon = icon(<><circle cx="12" cy="7" r="3.5" /><path d="M5 21v-3a7 7 0 0 1 14 0v3" /><path d="M8.5 5h7" /></>);
export const FuelIcon = icon(<><path d="M5 21V5a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v16H5z" /><path d="M5 10h10M15 8l3 3v7a1.5 1.5 0 0 0 3 0v-8l-3-3" /></>);
export const DrillIcon = icon(<><circle cx="7" cy="7" r="2.5" /><circle cx="17" cy="7" r="2.5" /><circle cx="12" cy="10" r="2.5" /><path d="M3 20v-3a4 4 0 0 1 4-4M21 20v-3a4 4 0 0 0-4-4M7.5 20v-2a4.5 4.5 0 0 1 9 0v2" /></>);
export const HomeIcon = icon(<><path d="M4 11l8-7 8 7" /><path d="M6 10v10h12V10" /></>);
export const CompassIcon = icon(<><circle cx="12" cy="12" r="9" /><path d="M15.5 8.5l-2 5-5 2 2-5z" /></>);
export const BookIcon = icon(<><path d="M5 4h11a2 2 0 0 1 2 2v14H7a2 2 0 0 1-2-2z" /><path d="M5 18a2 2 0 0 1 2-2h11" /></>);
export const TaskIcon = icon(<><rect x="4" y="4" width="16" height="16" rx="2" /><path d="M8 12l3 3 5-6" /></>);
export const ChartIcon = icon(<path d="M6 20V10M12 20V4M18 20v-7" />);
export const GearIcon = icon(<><circle cx="12" cy="12" r="3" /><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1" /></>);
export const MoreIcon = icon(<><circle cx="5" cy="12" r="1.2" /><circle cx="12" cy="12" r="1.2" /><circle cx="19" cy="12" r="1.2" /></>);
export const AlertIcon = icon(<><path d="M12 3l10 18H2z" /><path d="M12 10v5M12 18v.01" /></>);
export const HelpIcon = icon(<><circle cx="12" cy="12" r="9" /><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17v.01" /></>);
export const RefreshIcon = icon(<><path d="M20 8a8 8 0 0 0-14.5-2.5M4 4v4h4" /><path d="M4 16a8 8 0 0 0 14.5 2.5M20 20v-4h-4" /></>);
export const OffIcon = icon(<><circle cx="12" cy="12" r="9" /><path d="M5.6 5.6l12.8 12.8" /></>);
export const ShipIcon = icon(<><path d="M3 15h18l-2.5 5h-13z" /><path d="M6 15V9h9v6M9 9V5h4v4" /></>);
export const PlusIcon = icon(<path d="M12 5v14M5 12h14" />);
export const EditIcon = icon(<><path d="M4 20h4L19 9l-4-4L4 16z" /><path d="M13.5 6.5l4 4" /></>);
export const XIcon = icon(<path d="M6 6l12 12M18 6L6 18" />);

/** Pelorus mark: a pelorus vane (sighting compass), not a stock logo. */
export function PelorusMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <path d="M16 3L27 28 16 22 5 28z" className="fill-accent" />
      <path d="M16 3L16 22 5 28z" className="fill-accent opacity-60" />
    </svg>
  );
}

/** Line drawing of a cargo ship, in place of a photo. */
export function ShipSketch({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 240 110" className={className} fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
      <path d="M8 74h206l-16 22H30z" />
      <path d="M150 74V44h28v30M156 44V32h16v12M164 32V22" />
      <path d="M40 74V58h24v16M66 74V52h24v22M92 74V58h24v16M118 74V52h24v22" />
      <path d="M40 66h24M66 62h24M92 66h24M118 62h24" />
      <path d="M0 102c20-6 40 6 60 0s40-6 60 0 40 6 60 0 40-6 60 0" strokeOpacity="0.5" />
    </svg>
  );
}
