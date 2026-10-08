// Bridge notation: degrees and decimal minutes, three-digit headings, Z for UTC.

const pad = (n: number, width: number) => String(n).padStart(width, "0");

function degMin(value: number, degWidth: number, pos: string, neg: string): string {
  const hemi = value < 0 ? neg : pos;
  // Round on thousandths of a minute first, so 59.9996' never prints as 60.000'.
  const totalMilliMin = Math.round(Math.abs(value) * 60_000);
  const deg = Math.floor(totalMilliMin / 60_000);
  const min = (totalMilliMin % 60_000) / 1000;
  return `${pad(deg, degWidth)}°${min.toFixed(3).padStart(6, "0")}′${hemi}`;
}

/** 36.512 -> "36°30.720′N" */
export const formatLat = (lat: number) => degMin(lat, 2, "N", "S");

/** 27.204 -> "027°12.240′E" */
export const formatLon = (lon: number) => degMin(lon, 3, "E", "W");

/** 7.2 -> "007.2°" */
export const formatHeading = (deg: number) => `${deg.toFixed(1).padStart(5, "0")}°`;

/** 12.43 -> "12.4 kn" */
export const formatSpeed = (kn: number) => `${kn.toFixed(1)} kn`;

/** "08:31:05" for the given offset from UTC, in minutes. */
export function formatClock(date: Date, offsetMin = 0): string {
  const d = new Date(date.getTime() + offsetMin * 60_000);
  return `${pad(d.getUTCHours(), 2)}:${pad(d.getUTCMinutes(), 2)}:${pad(d.getUTCSeconds(), 2)}`;
}

/**
 * Nautical zone description: the correction from ship's time to UTC, so a
 * ship at UTC+3 keeps zone -3. Half-hour zones print as -5:30.
 */
export function formatZoneDescription(offsetMin: number): string {
  if (offsetMin === 0) return "ZD 0";
  const zd = -offsetMin;
  const sign = zd > 0 ? "+" : "−";
  const abs = Math.abs(zd);
  const h = Math.floor(abs / 60);
  const m = abs % 60;
  return `ZD ${sign}${h}${m ? `:${pad(m, 2)}` : ""}`;
}

/** Age of something in words a watch officer reads at a glance: "40 s", "12 min", "3 h". */
export function formatAge(fromIso: string | number, now: Date): string {
  const from = typeof fromIso === "number" ? fromIso : Date.parse(fromIso);
  const s = Math.max(0, Math.round((now.getTime() - from) / 1000));
  if (s < 90) return `${s} s`;
  const min = Math.round(s / 60);
  if (min < 90) return `${min} min`;
  return `${Math.round(min / 60)} h`;
}

/** Upper-case words for NMEA statuses, as the snapshot names them. */
export const NAV_STATUS_LABEL = {
  captured: "GNSS",
  no_feed: "NO FEED",
  no_fix: "NO FIX",
  invalid_checksum: "BAD CHECKSUM",
  unavailable: "UNAVAILABLE",
} as const;

const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];

/** Record book date: "2026-10-07" -> "07-OCT-2026". */
export function formatLogDate(isoDate: string): string {
  const [y, m, d] = isoDate.split("-");
  return `${d}-${MONTHS[Number(m) - 1]}-${y}`;
}

/** Ship's date (YYYY-MM-DD) at `date`, `offsetMin` east of UTC, shifted by `days`. */
export function shipDate(date: Date, offsetMin: number, days = 0): string {
  return new Date(date.getTime() + offsetMin * 60_000 + days * 86_400_000).toISOString().slice(0, 10);
}

const MONTHS_TITLE = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** An instant in ship's time: "08-Oct-2026 23:14 LT" (`offsetMin` east of UTC, the ship's own offset). */
export function formatShipDateTime(iso: string | number, offsetMin: number): string {
  const d = new Date((typeof iso === "number" ? iso : Date.parse(iso)) + offsetMin * 60_000);
  return `${pad(d.getUTCDate(), 2)}-${MONTHS_TITLE[d.getUTCMonth()]}-${d.getUTCFullYear()} ${pad(d.getUTCHours(), 2)}:${pad(d.getUTCMinutes(), 2)} LT`;
}

/**
 * Typed latitude or longitude -> decimal degrees, or null when it is not one.
 * Accepts "40.9712", "-40.9712", "40 58.27 N" and "40°58.27'N" (degrees, decimal minutes, hemisphere).
 */
export function parseCoordinate(text: string, axis: "lat" | "lon"): number | null {
  const t = text.trim().toUpperCase().replace(",", ".");
  if (t === "") return null;
  const limit = axis === "lat" ? 90 : 180;
  const plain = /^[-+]?\d+(\.\d+)?$/.exec(t);
  if (plain) {
    const v = Number(t);
    return Math.abs(v) <= limit ? v : null;
  }
  const dm = /^(\d{1,3})\s*[ °]\s*(\d{1,2}(?:\.\d+)?)\s*'?\s*([NSEW])$/.exec(t);
  if (!dm) return null;
  const hemi = dm[3]!;
  if (!(axis === "lat" ? "NS" : "EW").includes(hemi)) return null;
  const minutes = Number(dm[2]);
  if (minutes >= 60) return null;
  const v = Number(dm[1]) + minutes / 60;
  if (v > limit) return null;
  return hemi === "S" || hemi === "W" ? -v : v;
}

const pad2 = (n: number) => String(n).padStart(2, "0");

/** "2026-10-10T06:00" typed in ship's time (`offsetMin` east of UTC) -> the instant as an ISO string with offset. */
export function shipLocalToIso(local: string, offsetMin: number): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(local);
  if (!m) return null;
  const [y, mo, d, h, mi] = m.slice(1).map(Number) as [number, number, number, number, number];
  const utc = Date.UTC(y, mo - 1, d, h, mi) - offsetMin * 60_000;
  return Number.isNaN(utc) ? null : new Date(utc).toISOString();
}

/** An instant -> "2026-10-10T06:00" in ship's time, for a datetime-local field. */
export function isoToShipLocal(iso: string, offsetMin: number): string {
  const d = new Date(Date.parse(iso) + offsetMin * 60_000);
  return `${d.getUTCFullYear()}-${pad2(d.getUTCMonth() + 1)}-${pad2(d.getUTCDate())}T${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}`;
}
