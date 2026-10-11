import { useState } from "react";
import { useBridgeStatus, useManualFix, useSetManualFix } from "../api/queries";
import { formatAge, formatLat, formatLon } from "../lib/format";
import { useNow } from "../lib/useNow";
import { INPUT, OfficerSelect, failText, useOfficerPin } from "./OfficerPin";
import { CompassIcon } from "./icons";
import { Card, CardHeader, Tag, buttonPrimary, buttonSecondary } from "./ui";

const num = (s: string): number | null => (s.trim() === "" || Number.isNaN(Number(s.replace(",", "."))) ? null : Number(s.replace(",", ".")));

/** Degrees and decimal minutes, as on a chart, to signed decimal degrees. */
function toDegrees(deg: string, min: string, negative: boolean, maxDeg: number): number | null {
  const d = num(deg);
  const m = num(min) ?? 0;
  if (d === null || d < 0 || d > maxDeg || m < 0 || m >= 60) return null;
  const v = d + m / 60;
  if (v > maxDeg) return null;
  return negative ? -v : v;
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-label uppercase text-muted">
      {label}
      {children}
    </label>
  );
}

/**
 * No NMEA feed on board: an officer types the position, course and speed. The ship server uses them in place of
 * the feed for a few hours and marks them "manual" on the status bar and on every draft opened meanwhile.
 * A working feed always wins.
 */
export function ManualFixCard() {
  const now = useNow();
  const status = useBridgeStatus().data;
  const fixQ = useManualFix();
  const set = useSetManualFix();
  const who = useOfficerPin();
  const [latD, setLatD] = useState("");
  const [latM, setLatM] = useState("");
  const [south, setSouth] = useState(false);
  const [lonD, setLonD] = useState("");
  const [lonM, setLonM] = useState("");
  const [west, setWest] = useState(false);
  const [cog, setCog] = useState("");
  const [sog, setSog] = useState("");
  const [hdg, setHdg] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const fix = fixQ.data?.fix ?? null;
  const feedWorks = status?.nav.status === "captured" && !status.nav.feed?.startsWith("manual://");
  const latitude = toDegrees(latD, latM, south, 90);
  const longitude = toDegrees(lonD, lonM, west, 180);
  const cogV = num(cog);
  const sogV = num(sog);
  const hdgV = num(hdg);
  const bad = (v: number | null, raw: string, lo: number, hi: number) => raw.trim() !== "" && (v === null || v < lo || v >= hi);
  const valid =
    !!who.officer && latitude !== null && longitude !== null && !bad(cogV, cog, 0, 360) && !bad(hdgV, hdg, 0, 360) && !bad(sogV, sog, 0, 61);

  const submit = async () => {
    if (!valid || !who.officer || latitude === null || longitude === null) return;
    setMsg(null);
    try {
      await set.mutateAsync({ officerId: who.officer.user_id, fix: { latitude, longitude, cog_deg: cogV, sog_kn: sogV, heading_deg: hdgV } });
      setMsg({ ok: true, text: "Position saved. It is marked manual and stands in for the feed until a feed delivers." });
    } catch (e) {
      setMsg({ ok: false, text: failText(e, "Nothing was saved.") });
    }
  };

  return (
    <Card>
      <CardHeader icon={<CompassIcon />} title="Position without NMEA" />
      <div className="flex flex-col gap-4 px-5 pb-5">
        <p className="text-sm text-muted">
          No feed connected? Type the position, course and speed. They show on the status bar and fill new drafts, always marked{" "}
          <span className="num">manual</span>, for {Math.round((fixQ.data?.max_age_min ?? 180) / 60)} hours.
          {feedWorks && " A working NMEA feed is delivering now and takes precedence."}
        </p>
        {fix && (
          <div className="flex flex-wrap items-center gap-3 rounded border border-line bg-surface px-3 py-2 text-sm">
            <Tag tone="accent">Manual</Tag>
            <span className="num">
              {formatLat(fix.latitude)} {formatLon(fix.longitude)}
            </span>
            <span className="text-muted">
              {fix.officer_name}, {formatAge(new Date(fix.entered_at).getTime(), now)} ago
            </span>
            <button type="button" className="ml-auto text-sm font-medium text-accent" onClick={() => void set.mutateAsync(null)}>
              Clear
            </button>
          </div>
        )}
        <form
          aria-label="Manual position"
          className="flex flex-col gap-3"
          onSubmit={(ev) => {
            ev.preventDefault();
            void submit();
          }}
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="grid grid-cols-[1fr_1fr_5rem] gap-2">
              <Field label="Latitude °">
                <input inputMode="decimal" value={latD} onChange={(ev) => setLatD(ev.target.value)} placeholder="40" className={`${INPUT} font-mono`} />
              </Field>
              <Field label="Minutes ′">
                <input inputMode="decimal" value={latM} onChange={(ev) => setLatM(ev.target.value)} placeholder="30.500" className={`${INPUT} font-mono`} />
              </Field>
              <Field label="N / S">
                <select value={south ? "S" : "N"} onChange={(ev) => setSouth(ev.target.value === "S")} className={INPUT}>
                  <option>N</option>
                  <option>S</option>
                </select>
              </Field>
            </div>
            <div className="grid grid-cols-[1fr_1fr_5rem] gap-2">
              <Field label="Longitude °">
                <input inputMode="decimal" value={lonD} onChange={(ev) => setLonD(ev.target.value)} placeholder="029" className={`${INPUT} font-mono`} />
              </Field>
              <Field label="Minutes ′">
                <input inputMode="decimal" value={lonM} onChange={(ev) => setLonM(ev.target.value)} placeholder="15.000" className={`${INPUT} font-mono`} />
              </Field>
              <Field label="E / W">
                <select value={west ? "W" : "E"} onChange={(ev) => setWest(ev.target.value === "W")} className={INPUT}>
                  <option>E</option>
                  <option>W</option>
                </select>
              </Field>
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Field label="COG °">
              <input inputMode="decimal" value={cog} onChange={(ev) => setCog(ev.target.value)} className={`${INPUT} font-mono`} />
            </Field>
            <Field label="Heading °">
              <input inputMode="decimal" value={hdg} onChange={(ev) => setHdg(ev.target.value)} className={`${INPUT} font-mono`} />
            </Field>
            <Field label="SOG kn">
              <input inputMode="decimal" value={sog} onChange={(ev) => setSog(ev.target.value)} className={`${INPUT} font-mono`} />
            </Field>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <OfficerSelect state={who} label="Entered by" />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" disabled={!valid || set.isPending} className={`${buttonPrimary} px-5 disabled:opacity-50`}>
              {set.isPending ? "Saving…" : "Use this position"}
            </button>
            {fix && (
              <button type="button" className={`${buttonSecondary} px-5`} onClick={() => void set.mutateAsync(null)}>
                Clear manual position
              </button>
            )}
          </div>
          {msg && (
            <p role="status" className={`text-sm ${msg.ok ? "text-ok" : "text-alarm"}`}>
              {msg.text}
            </p>
          )}
        </form>
      </div>
    </Card>
  );
}
