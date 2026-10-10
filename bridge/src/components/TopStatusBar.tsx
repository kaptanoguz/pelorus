import type { ReactNode } from "react";
import type { BridgeStatus, Voyage } from "../api/types";
import {
  formatClock,
  formatHeading,
  formatLat,
  formatLon,
  formatShipDateTime,
  formatZoneDescription,
} from "../lib/format";
import { ClockIcon, FlagIcon, GaugeIcon, HeadingIcon, PinIcon, ShipSketch } from "./icons";
import { SystemHealth, navUnavailable, type HealthInput } from "./SystemHealth";
import { Card, StatusBadge, Tag } from "./ui";

export interface TopStatusBarProps extends HealthInput {
  /** The voyage plan, for the ETA. Undefined while it is loading. */
  voyage?: Voyage | null;
  /** Retry the ship server (shown while it is offline). */
  onRetry?: () => void;
  /** The all-in-one bridge screen: no vessel card (the header has the name) and a short health block. */
  compact?: boolean;
}

/** PC clock vs GNSS UTC beyond this is flagged. */
const CLOCK_OFFSET_WARN_S = 2;

const DATE_FMT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", weekday: "short", timeZone: "UTC" });

/** "nmea0183://bridge-gps-1" -> "NMEA 0183"; the full feed is in the tooltip. */
function feedLabel(feed: string | null | undefined): string {
  const scheme = feed?.split("://")[0] ?? "";
  return { nmea0183: "NMEA 0183", nmea2000: "NMEA 2000", signalk: "Signal K", manual: "Manual" }[scheme] ?? "GNSS";
}

function Metric({ icon, label, children, sub, title, className = "" }: { icon: ReactNode; label: string; children: ReactNode; sub?: ReactNode; title?: string; className?: string }) {
  return (
    <div title={title} className={`flex min-w-0 flex-col gap-2 px-5 py-4 ${className}`}>
      <span className="flex items-center gap-2 whitespace-nowrap text-xs font-medium uppercase tracking-[0.06em] text-muted">
        <span className="text-accent">{icon}</span>
        {label}
      </span>
      <span className="whitespace-nowrap font-mono text-data font-medium tabular-nums text-ink">{children}</span>
      {sub && <span className="text-xs text-muted">{sub}</span>}
    </div>
  );
}

const Unit = ({ children }: { children: ReactNode }) => <span className="ml-1 text-sm font-normal text-muted">{children}</span>;
const Blank = () => <span className="text-muted">—</span>;

function VesselCard({ status, navOff }: { status: BridgeStatus | undefined; navOff: { label: string } | null }) {
  const v = status?.vessel;
  return (
    <Card className="relative flex min-h-[10rem] flex-col justify-between overflow-hidden p-5">
      <ShipSketch className="pointer-events-none absolute -right-4 bottom-0 w-56 text-line" />
      <div className="relative flex flex-col gap-1">
        <span className="text-xl font-semibold uppercase tracking-wide text-ink">{v?.name ?? "—"}</span>
        <span className="flex items-center gap-3 font-mono text-sm text-muted">
          {v ? `IMO ${v.imo}` : "IMO —"}
          {v && <Tag>{v.flag}</Tag>}
        </span>
        {v && <span className="text-sm text-muted">{v.vessel_type}</span>}
        <span className="mt-2">
          <StatusBadge health={!status ? "unknown" : navOff ? "caution" : "ok"}>{!status ? "Status unknown" : navOff ? "Navigation unavailable" : "Navigation live"}</StatusBadge>
        </span>
      </div>
    </Card>
  );
}

/**
 * The ETA the officer typed into the voyage plan, never calculated here: the next port whose ETA is still ahead,
 * else the voyage's final ETA.
 */
export function nextEta(voyage: Voyage | null | undefined, now: Date): { at: string; port: string | null } | null {
  const plan = voyage?.plan;
  if (!plan) return null;
  const ahead = plan.ports.find((p) => p.eta_at && new Date(p.eta_at).getTime() > now.getTime());
  if (ahead?.eta_at) return { at: ahead.eta_at, port: ahead.name };
  return plan.eta_at ? { at: plan.eta_at, port: null } : null;
}

function EtaMetric({ voyage, offsetMin, now }: { voyage: Voyage | null | undefined; offsetMin: number; now: Date }) {
  const next = nextEta(voyage, now);
  const plan = voyage?.plan;
  const voyageLabel = plan?.voyage_no ? `Voyage ${plan.voyage_no}` : "Voyage plan";
  const sub =
    voyage === undefined ? "Loading the plan" : !plan ? "No voyage plan entered" : next ? (next.port ? `${next.port} · ${voyageLabel}` : voyageLabel) : "ETA not entered in the plan";
  return (
    <Metric icon={<FlagIcon size={18} />} label="ETA" sub={sub}>
      {next ? <span className="text-base">{formatShipDateTime(next.at, offsetMin)}</span> : <Blank />}
    </Metric>
  );
}

function NavCard(props: TopStatusBarProps & { navOff: { label: string; detail: string } | null }) {
  const { now, status, navOff } = props;
  const vessel = status?.vessel;
  const nav = navOff ? null : status?.nav;
  const offset = nav?.system_clock_offset_s;

  return (
    <Card className="grid grid-cols-2 divide-line sm:grid-cols-[auto_minmax(13rem,1.4fr)_auto_auto_auto] sm:divide-x">
      <Metric
        icon={<ClockIcon size={18} />}
        label="UTC"
        sub={
          <>
            {DATE_FMT.format(now)}
            {vessel && (
              <span className="block whitespace-nowrap">
                Ship time {formatClock(now, vessel.ship_time_offset_min).slice(0, 5)} · {formatZoneDescription(vessel.ship_time_offset_min)}
              </span>
            )}
          </>
        }
      >
        {formatClock(now)}
        <Unit>Z</Unit>
      </Metric>

      <Metric className="col-span-2 sm:col-span-1" icon={<PinIcon size={18} />} label={nav ? `Position (${feedLabel(nav.feed)})` : "Position"} title={nav?.feed ?? undefined}>
        {nav && nav.latitude != null && nav.longitude != null ? (
          <span className="flex flex-col leading-tight">
            <span>{formatLat(nav.latitude)}</span>
            <span>{formatLon(nav.longitude)}</span>
          </span>
        ) : (
          <span title={navOff?.detail} className="flex flex-col">
            <span className="text-alarm">{navOff?.label ?? "NO POSITION"}</span>
            {navOff?.detail && <span className="max-w-[18rem] truncate font-sans text-xs font-normal text-muted">{navOff.detail}</span>}
          </span>
        )}
      </Metric>

      <Metric icon={<GaugeIcon size={18} />} label="SOG">
        {nav?.sog_kn != null ? (
          <>
            {nav.sog_kn.toFixed(1)}
            <Unit>kn</Unit>
          </>
        ) : (
          <Blank />
        )}
      </Metric>

      <Metric
        icon={<HeadingIcon size={18} />}
        label="HDG"
        sub={
          offset != null && Math.abs(offset) > CLOCK_OFFSET_WARN_S ? (
            <span className="text-caution">
              PC clock {offset > 0 ? "+" : "−"}
              {Math.abs(offset).toFixed(1)} s vs GNSS
            </span>
          ) : undefined
        }
      >
        {nav?.heading_deg != null ? formatHeading(nav.heading_deg) : <Blank />}
      </Metric>

      <EtaMetric voyage={props.voyage} offsetMin={vessel?.ship_time_offset_min ?? 0} now={now} />
    </Card>
  );
}

/** Top row: vessel, navigation from the NMEA snapshot, and feed health. */
export function TopStatusBar(props: TopStatusBarProps) {
  const navOff = navUnavailable(props);
  if (props.compact) {
    return (
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(15rem,0.34fr)]">
        <NavCard {...props} navOff={navOff} />
        <SystemHealth {...props} onRetry={props.onRetry} compact />
      </div>
    );
  }
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(16rem,1fr)_minmax(0,2.6fr)_minmax(15rem,1fr)]">
      <VesselCard status={props.status} navOff={navOff} />
      <NavCard {...props} navOff={navOff} />
      <SystemHealth {...props} onRetry={props.onRetry} />
    </div>
  );
}
