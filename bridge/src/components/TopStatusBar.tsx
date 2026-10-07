import type { BridgeStatus, NmeaSnapshot } from "../api/types";
import {
  NAV_STATUS_LABEL,
  formatAge,
  formatClock,
  formatHeading,
  formatLat,
  formatLon,
  formatSpeed,
  formatZoneDescription,
} from "../lib/format";
import { HaltIcon, LinkIcon, LinkOffIcon, SyncIcon, SyncOffIcon } from "./icons";
import { ThemeToggle } from "./ThemeToggle";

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
}

/** PC clock vs GNSS UTC beyond this is flagged. */
const CLOCK_OFFSET_WARN_S = 2;

function Cell({ label, children, wide = false }: { label: string; children: React.ReactNode; wide?: boolean }) {
  return (
    <div className={`flex min-w-0 flex-col justify-center gap-0.5 px-3 ${wide ? "min-w-[15rem]" : ""}`}>
      <span className="text-[0.6875rem] uppercase tracking-[0.12em] text-muted">{label}</span>
      {children}
    </div>
  );
}

function Value({ children, tone = "ink" }: { children: React.ReactNode; tone?: "ink" | "muted" | "caution" | "alarm" }) {
  const color = { ink: "text-ink", muted: "text-muted", caution: "text-caution", alarm: "text-alarm" }[tone];
  return <span className={`whitespace-nowrap font-mono text-data tabular-nums ${color}`}>{children}</span>;
}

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

export function TopStatusBar(props: TopStatusBarProps) {
  const { now, status, statusAt, serverReachable } = props;
  const vessel = status?.vessel;
  const navOff = navUnavailable(props);
  const nav = navOff ? null : status?.nav;
  const offset = nav?.system_clock_offset_s;
  const sync = status?.sync;

  return (
    <header className="flex flex-wrap items-stretch divide-x divide-line border-b border-line bg-surface py-2">
      <Cell label={vessel ? `IMO ${vessel.imo}` : "Vessel"}>
        <span className="truncate text-base font-semibold tracking-wide text-ink">{vessel?.name ?? "—"}</span>
      </Cell>

      <Cell label="UTC">
        <Value>{formatClock(now)}Z</Value>
      </Cell>

      <Cell label={vessel ? `Ship time · ${formatZoneDescription(vessel.ship_time_offset_min)}` : "Ship time"}>
        <Value tone={vessel ? "ink" : "muted"}>{vessel ? formatClock(now, vessel.ship_time_offset_min) : "--:--:--"}</Value>
      </Cell>

      <Cell label={nav ? `Position · ${nav.feed ?? "GNSS"}` : "Position"} wide>
        {nav && nav.latitude != null && nav.longitude != null ? (
          <Value>
            {formatLat(nav.latitude)} {formatLon(nav.longitude)}
          </Value>
        ) : (
          <span title={navOff?.detail} className="flex flex-col">
            <Value tone="alarm">{navOff?.label ?? "NO POSITION"}</Value>
            {navOff?.detail && <span className="max-w-[18rem] truncate text-xs text-muted">{navOff.detail}</span>}
          </span>
        )}
      </Cell>

      <Cell label="SOG">
        <Value tone={nav?.sog_kn != null ? "ink" : "muted"}>{nav?.sog_kn != null ? formatSpeed(nav.sog_kn) : "—"}</Value>
      </Cell>

      <Cell label="HDG">
        <Value tone={nav?.heading_deg != null ? "ink" : "muted"}>
          {nav?.heading_deg != null ? formatHeading(nav.heading_deg) : "—"}
        </Value>
      </Cell>

      {offset != null && Math.abs(offset) > CLOCK_OFFSET_WARN_S && (
        <Cell label="PC clock">
          <Value tone="caution">
            {offset > 0 ? "+" : "−"}
            {Math.abs(offset).toFixed(1)} s vs GNSS
          </Value>
        </Cell>
      )}

      <div className="ml-auto flex flex-wrap items-stretch divide-x divide-line">
        <Cell label="Ship server">
          {serverReachable ? (
            <span className="flex items-center gap-2 text-ok">
              <LinkIcon />
              <span className="text-sm font-medium uppercase">Connected</span>
            </span>
          ) : (
            <span role="status" className="flex items-center gap-2 text-alarm">
              <LinkOffIcon />
              <span className="text-sm font-medium">
                <span className="uppercase">Offline</span>
                {statusAt ? <span className="font-mono"> · {formatAge(statusAt, now)}</span> : null}
              </span>
            </span>
          )}
        </Cell>

        <Cell label="Office sync">
          {!sync || !serverReachable ? (
            <span className="text-sm uppercase text-muted">Unknown</span>
          ) : sync.state === "online" ? (
            <span className="flex items-center gap-2 text-ok">
              <SyncIcon />
              <span className="text-sm font-medium uppercase">Online</span>
            </span>
          ) : sync.state === "offline" ? (
            <span title={sync.detail ?? undefined} className="flex items-center gap-2 text-caution">
              <SyncOffIcon />
              <span className="text-sm font-medium uppercase">
                Offline · {sync.unsent_events} queued
              </span>
            </span>
          ) : (
            <span role="alert" title={sync.detail ?? undefined} className="flex items-center gap-2 text-alarm">
              <HaltIcon />
              <span className="text-sm font-medium uppercase">Halted · check</span>
            </span>
          )}
        </Cell>

        <div className="flex items-center px-3">
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
