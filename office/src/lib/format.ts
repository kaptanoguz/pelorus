const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
const pad = (n: number, w = 2) => String(n).padStart(w, "0");

/** A moment as ship's time: a Date whose UTC fields read as the ship's clock. */
function shipClock(iso: string, utcOffsetMin: number): Date {
  return new Date(Date.parse(iso) + utcOffsetMin * 60_000);
}

/** "2026-10-07" -> "07-OCT-2026", the record book date format. */
export function bookDate(ymd: string): string {
  const [y, m, d] = ymd.split("-");
  return `${d}-${MONTHS[Number(m) - 1] ?? "???"}-${y}`;
}

export function shipTime(iso: string, utcOffsetMin: number): string {
  const t = shipClock(iso, utcOffsetMin);
  return `${pad(t.getUTCHours())}:${pad(t.getUTCMinutes())}`;
}

export function shipDateTime(iso: string, utcOffsetMin: number): string {
  const t = shipClock(iso, utcOffsetMin);
  return `${pad(t.getUTCDate())}-${MONTHS[t.getUTCMonth()]}-${t.getUTCFullYear()} ${pad(t.getUTCHours())}:${pad(t.getUTCMinutes())}`;
}

export function zoneLabel(utcOffsetMin: number): string {
  if (utcOffsetMin === 0) return "UTC";
  const sign = utcOffsetMin > 0 ? "+" : "−";
  const a = Math.abs(utcOffsetMin);
  return `UTC${sign}${Math.floor(a / 60)}${a % 60 ? `:${pad(a % 60)}` : ""}`;
}

/** 40.9712 -> "40°58.27'N" */
export function latLon(value: number | null, axis: "lat" | "lon"): string {
  if (value === null) return "—";
  const hemi = axis === "lat" ? (value >= 0 ? "N" : "S") : value >= 0 ? "E" : "W";
  const a = Math.abs(value);
  const deg = Math.floor(a);
  const min = (a - deg) * 60;
  return `${pad(deg, axis === "lat" ? 2 : 3)}°${min.toFixed(2).padStart(5, "0")}'${hemi}`;
}

export function shortHash(h: string): string {
  return `${h.slice(0, 8)}…${h.slice(-4)}`;
}

export function age(iso: string | null, now: Date): string {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((now.getTime() - Date.parse(iso)) / 1000));
  if (s < 90) return "just now";
  const m = Math.round(s / 60);
  if (m < 90) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 48) return `${h} h ago`;
  return `${Math.round(h / 24)} d ago`;
}

export function isoDate(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function rankLabel(rank: string): string {
  return rank.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function fieldValue(v: { value: unknown; unit: string | null }): string {
  const value = v.value === null ? "—" : typeof v.value === "boolean" ? (v.value ? "yes" : "no") : String(v.value);
  return v.unit ? `${value} ${v.unit}` : value;
}
