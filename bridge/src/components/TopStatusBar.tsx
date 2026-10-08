import type { ReactNode } from "react";
import type { BridgeStatus, NmeaSnapshot, Voyage } from "../api/types";
import {
  NAV_STATUS_LABEL,
  formatAge,
  formatClock,
  formatHeading,
  formatLat,
  formatLon,
  formatShipDateTime,
  formatZoneDescription,
} from "../lib/format";
import { ClockIcon, FlagIcon, GaugeIcon, HaltIcon, HeadingIcon, LinkOffIcon, PinIcon, ShipSketch } from "./icons";
import { Card, Tag } from "./ui";

export interface TopStatusBarProps {
  now: Date;
  /** Last status from the ship server; may be from the cache. */
  status: BridgeStatus | undefined;
  /** When `status` was last received (ms epoch), 0 if never. */
  statusAt: number;
  /** Did the last poll of the ship server succeed? */
  serverReachable: boolean;
  /** Navigation older than this is not shown as current. */
  navStaleMs: number;
  /** The voyage plan, for the ETA. Undefined while it is loading. */
  voyage?: Voyage | null;
}

/** PC clock vs GNSS UTC beyond this is flagged. */
const CLOCK_OFFSET_WARN_S = 2;

const DATE_FMT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", weekday: "short", timeZone: "UTC" });

/**
 * Why navigation values are not shown, or null when they are current.
 * Never shows an old position as if it were now: a lost feed or a silent
 * ship server blanks the values and says why.
 */
function navUnavailable(p: TopStatusBarProps): { label: string; detail: string } | null {
  const { status, statusAt, now, navStaleMs, serverReachable } = p;
  if (!status) return { label: "NO DATA", detail: "No data from the ship server yet" };
  if (!serverReachable || now.getTime() - statusAt > navStaleMs) {
    return { label: "NO DATA", detail: `Ship server silent for ${formatAge(statusAt, now)}` };
  }
  const nav: NmeaSnapshot = status.nav;
  if (nav.status !== "captured") {
    return { label: NAV_STATUS_LABEL[nav.status], detail: nav.reason ?? "" };
  }
  return null;
}

/** "nmea0183://bridge-gps-1" -> "NMEA 0183"; the full feed is in the tooltip. */
function feedLabel(feed: string | null | undefined): string {
  const scheme = feed?.split("://")[0] ?? "";
  return { nmea0183: "NMEA 0183", nmea2000: "NMEA 2000", signalk: "Signal K", manual: "Manual" }[scheme] ?? "GNSS";
}

function Metric({ icon, label, children, sub, title }: { icon: ReactNode; label: string; children: ReactNode; sub?: ReactNode; title?: string }) {
  return (
    <div title={title} className="flex min-w-0 flex-col gap-2 px-5 py-4">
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

function VesselCard({ status }: { status: BridgeStatus | undefined }) {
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

      <Metric icon={<PinIcon size={18} />} label={nav ? `Position (${feedLabel(nav.feed)})` : "Position"} title={nav?.feed ?? undefined}>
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

type Health = "ok" | "caution" | "alarm" | "unknown";

const DOT: Record<Health, string> = {
  ok: "bg-ok",
  caution: "bg-caution",
  alarm: "bg-alarm",
  unknown: "bg-line",
};

/**
 * Health of the feeds the bridge screen can actually see. No percentage:
 * there is nothing measured behind one.
 */
function HealthCard({ status, serverReachable, navOff, statusAt, now }: TopStatusBarProps & { navOff: { label: string } | null }) {
  const known = serverReachable && status !== undefined;
  const nav = status?.nav;
  const sync = status?.sync;
  const rows: { key: string; label: string; health: Health; title: string }[] = [
    { key: "server", label: "Server", health: serverReachable ? "ok" : "alarm", title: serverReachable ? "Ship server connected" : "Ship server offline" },
    {
      key: "nmea",
      label: "NMEA",
      health: !known ? "unknown" : nav?.status === "no_feed" || nav?.status === "unavailable" ? "alarm" : nav?.status === "invalid_checksum" ? "caution" : "ok",
      title: !known ? "Unknown" : nav?.status === "captured" ? "Feed live" : (nav?.reason ?? ""),
    },
    {
      key: "gps",
      label: "GPS",
      health: !known ? "unknown" : navOff ? "alarm" : "ok",
      title: !known ? "Unknown" : navOff ? navOff.label : "GNSS fix",
    },
    {
      key: "sync",
      label: "Sync",
      health: !known || !sync ? "unknown" : sync.state === "online" ? "ok" : sync.state === "offline" ? "caution" : "alarm",
      title: sync?.detail ?? (sync ? `Office sync ${sync.state}` : "Unknown"),
    },
  ];
  const bad = rows.filter((r) => r.health === "alarm" || r.health === "caution");

  return (
    <Card className="flex flex-col justify-between gap-4 p-5">
      <div className="flex flex-col gap-1">
        <span className="text-xs font-semibold uppercase tracking-[0.06em] text-ink">System health</span>
        {!serverReachable ? (
          <span role="status" className="flex items-center gap-2 text-sm font-medium text-alarm">
            <LinkOffIcon />
            Ship server offline{statusAt ? ` · last data ${formatAge(statusAt, now)} ago` : ""}
          </span>
        ) : sync?.state === "halted" ? (
          <span role="alert" title={sync.detail ?? undefined} className="flex items-center gap-2 text-sm font-medium text-alarm">
            <HaltIcon />
            Office sync halted · check
          </span>
        ) : sync?.state === "offline" ? (
          <span title={sync.detail ?? undefined} className="text-sm font-medium text-caution">
            Office sync offline · {sync.unsent_events} queued
          </span>
        ) : bad.length ? (
          <span className="text-sm font-medium text-caution">{bad.map((b) => b.label).join(", ")} degraded</span>
        ) : (
          <span className="text-sm font-medium text-ok">All feeds OK</span>
        )}
      </div>
      <ul className="grid grid-cols-4 gap-2">
        {rows.map((r) => (
          <li key={r.key} title={r.title} className="flex flex-col items-center gap-2">
            <span className={`h-3 w-3 rounded-full ${DOT[r.health]}`} aria-hidden="true" />
            <span className="text-xs font-medium uppercase text-muted">
              {r.label}
              <span className="sr-only">: {r.health}</span>
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Top row: vessel, navigation from the NMEA snapshot, and feed health. */
export function TopStatusBar(props: TopStatusBarProps) {
  const navOff = navUnavailable(props);
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(16rem,1fr)_minmax(0,2.6fr)_minmax(15rem,1fr)]">
      <VesselCard status={props.status} />
      <NavCard {...props} navOff={navOff} />
      <HealthCard {...props} navOff={navOff} />
    </div>
  );
}
