import type { BridgeStatus, NmeaSnapshot } from "../api/types";
import { NAV_STATUS_LABEL, formatAge, formatClock } from "../lib/format";
import { HaltIcon, LinkOffIcon, RefreshIcon } from "./icons";
import { Card, StatusBadge, type Health } from "./ui";

export interface HealthInput {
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

/**
 * Why navigation values are not shown, or null when they are current.
 * Never shows an old position as if it were now: a lost feed or a silent
 * ship server blanks the values and says why.
 */
export function navUnavailable(p: HealthInput): { label: string; detail: string } | null {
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

const utc = (iso: string | number) => `${formatClock(new Date(iso)).slice(0, 5)} UTC`;

interface Row {
  key: string;
  label: string;
  health: Health;
  word: string;
  detail: string;
  /** Longer reason for the tooltip. */
  hint?: string;
}

/**
 * Health of the feeds the bridge screen can actually see: server, NMEA, GPS and office sync. No percentage;
 * there is nothing measured behind one. Unknown is not the same as offline, and is shown as such.
 */
export function SystemHealth({ onRetry, compact = false, ...p }: HealthInput & { onRetry?: () => void; compact?: boolean }) {
  const { status, serverReachable, statusAt, now } = p;
  const navOff = navUnavailable(p);
  const known = serverReachable && status !== undefined;
  const nav = status?.nav;
  const sync = status?.sync;
  const lastConn = statusAt ? utc(statusAt) : null;
  const down = "Unavailable: ship server offline";

  const rows: Row[] = [
    serverReachable
      ? { key: "server", label: "Server", health: "ok", word: "Online", detail: "Ship server connected" }
      : { key: "server", label: "Server", health: "alarm", word: "Offline", detail: lastConn ? `Last connection ${lastConn}` : "Never connected since start" },
    !known
      ? { key: "nmea", label: "NMEA", health: "unknown", word: "Unknown", detail: down }
      : nav?.status === "captured"
        ? { key: "nmea", label: "NMEA", health: "ok", word: "Online", detail: "Feed live" }
        : nav?.status === "invalid_checksum"
          ? { key: "nmea", label: "NMEA", health: "caution", word: "Degraded", detail: "Invalid checksum", hint: nav.reason ?? undefined }
          : { key: "nmea", label: "NMEA", health: "alarm", word: "Offline", detail: "No feed", hint: nav?.reason ?? undefined },
    !known
      ? { key: "gps", label: "GPS", health: "unknown", word: "Unknown", detail: down }
      : navOff
        ? { key: "gps", label: "GPS", health: "alarm", word: "Offline", detail: nav?.status === "no_fix" ? "No position fix" : "Position not current" }
        : { key: "gps", label: "GPS", health: "ok", word: "Online", detail: "GNSS fix" },
    !known || !sync
      ? { key: "sync", label: "Sync", health: "unknown", word: "Unknown", detail: sync?.last_success_at ? `Last successful sync ${utc(sync.last_success_at)}` : down }
      : sync.state === "online"
        ? sync.unsent_events > 0
          ? { key: "sync", label: "Sync", health: "syncing", word: "Syncing", detail: `${sync.unsent_events} queued` }
          : { key: "sync", label: "Sync", health: "ok", word: "Online", detail: sync.last_success_at ? `Last successful sync ${utc(sync.last_success_at)}` : "Connected" }
        : sync.state === "offline"
          ? { key: "sync", label: "Sync", health: "caution", word: "Offline", detail: `${sync.unsent_events} queued${sync.last_success_at ? ` · last sync ${utc(sync.last_success_at)}` : ""}` }
          : { key: "sync", label: "Sync", health: "alarm", word: "Halted", detail: sync.detail ?? "Office sync halted" },
  ];
  const bad = rows.filter((r) => r.health === "alarm" || r.health === "caution");

  if (compact) {
    // One short block for the all-in-one bridge screen: the four feeds in two columns, a line only when something is wrong.
    return (
      <Card className="flex h-full flex-col justify-center gap-2 px-4 py-3" >
        <h2 className="sr-only">System health</h2>
        {!serverReachable ? (
          <span role="status" className="flex items-center gap-2 text-xs font-medium text-alarm">
            <LinkOffIcon />
            Ship server offline{statusAt ? ` · last data ${formatAge(statusAt, now)} ago` : ""}
            {onRetry && (
              <button type="button" onClick={onRetry} className="ml-auto flex min-h-[2.75rem] items-center gap-1 rounded-lg border border-line bg-raised px-3 text-ink">
                <RefreshIcon size={14} />
                Retry
              </button>
            )}
          </span>
        ) : sync?.state === "halted" ? (
          <span role="alert" title={sync.detail ?? undefined} className="text-xs font-medium text-alarm">
            Office sync halted · check
          </span>
        ) : null}
        <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
          {rows.map((r) => (
            <div key={r.key} title={r.hint ?? r.detail} className="flex min-w-0 flex-col gap-0.5">
              <dt className="text-xs font-medium uppercase tracking-[0.06em] text-muted">{r.label}</dt>
              <dd>
                <StatusBadge health={r.health}>{r.word}</StatusBadge>
              </dd>
            </div>
          ))}
        </dl>
      </Card>
    );
  }

  return (
    <Card className="flex h-full flex-col gap-3 p-5">
      <div className="flex flex-col gap-1">
        <h2 className="text-sm font-semibold uppercase tracking-[0.06em] text-ink">System health</h2>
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
      <dl className="flex flex-col">
        {rows.map((r) => (
          <div key={r.key} title={r.hint ?? r.detail} className="grid grid-cols-[3.5rem_minmax(0,1fr)] items-center gap-x-2 border-t border-line py-1.5 text-sm">
            <dt className="font-medium text-ink">{r.label}</dt>
            <dd className="flex flex-wrap items-baseline gap-x-2">
              <StatusBadge health={r.health}>{r.word}</StatusBadge>
              {r.health !== "ok" && <span className="text-xs text-muted">{r.detail}</span>}
            </dd>
          </div>
        ))}
      </dl>
      {!serverReachable && onRetry && (
        <button type="button" onClick={onRetry} className="inline-flex min-h-[2.75rem] w-fit items-center gap-2 rounded-lg border border-line bg-raised px-4 text-sm font-medium text-ink">
          <RefreshIcon size={16} />
          Retry
        </button>
      )}
    </Card>
  );
}
