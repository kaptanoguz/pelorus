import { useEffect, useState } from "react";
import { bridgeApi, useNmea, useNmeaOverride, useSaveNmea } from "../api/queries";
import type { NmeaConfig, NmeaFeedStatus, NmeaKind, NmeaTestResult } from "../api/types";
import { formatAge } from "../lib/format";
import { INPUT, OfficerSelect, PinField, failText, useOfficerPin } from "./OfficerPin";
import { CompassIcon } from "./icons";
import { Card, CardHeader, Tag, buttonPrimary, buttonSecondary, type Tone } from "./ui";

const KINDS: [NmeaKind, string][] = [
  ["udp", "NMEA 0183 over UDP (listen)"],
  ["tcp", "NMEA 0183 over TCP (connect)"],
  ["signalk_ws", "Signal K (WebSocket)"],
  ["signalk", "Signal K (TCP delta stream)"],
  ["serial", "Serial port"],
];
const BAUD_CHOICES = [4800, 38400, 9600, 115200];
const DEFAULT_PORT: Record<NmeaKind, number> = { udp: 10110, tcp: 10110, signalk: 8375, signalk_ws: 3000, serial: 10110 };

const STATE: Record<NmeaFeedStatus["state"], [string, Tone]> = {
  off: ["Off", "info"],
  waiting: ["Waiting for data", "caution"],
  receiving: ["Receiving", "ok"],
  silent: ["Silent", "alarm"],
};

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-label uppercase text-muted">
      {label}
      {children}
      {hint && <span className="text-xs font-normal normal-case tracking-normal">{hint}</span>}
    </label>
  );
}

/** The navigation feed behind every draft: where the sentences come from, and whether they are arriving. */
export function NmeaCard() {
  const q = useNmea();
  const save = useSaveNmea();
  const who = useOfficerPin("master");
  const crew = useOfficerPin();
  const override = useNmeaOverride();
  const [testing, setTesting] = useState(false);
  const [tested, setTested] = useState<NmeaTestResult | null>(null);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<NmeaConfig>({ enabled: false, kind: "udp", host: "", port: 10110, device: "", baud: 4800 });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const v = q.data;

  useEffect(() => {
    if (v && !editing) setForm(v.config);
  }, [v, editing]);

  const portOk = Number.isInteger(form.port) && form.port >= 1 && form.port <= 65535;
  const targetOk =
    !form.enabled ||
    (form.kind === "udp" && portOk) ||
    ((form.kind === "tcp" || form.kind === "signalk" || form.kind === "signalk_ws") && /^[A-Za-z0-9][A-Za-z0-9.-]*$|^[0-9A-Fa-f:]+$/.test(form.host.trim()) && portOk) ||
    (form.kind === "serial" && /^\/dev\/[A-Za-z0-9._\-/]+$/.test(form.device.trim()) && !form.device.includes(".."));
  const valid = targetOk && who.complete;

  const submit = async () => {
    if (!valid || !who.officer) return;
    setMsg(null);
    try {
      await save.mutateAsync({ ...form, host: form.host.trim(), device: form.device.trim(), officer_id: who.officer.user_id, pin: who.pin });
      who.setPin("");
      setEditing(false);
      setMsg({ ok: true, text: form.enabled ? "NMEA feed saved and restarted." : "NMEA feed switched off." });
    } catch (e) {
      who.setPin("");
      setMsg({ ok: false, text: failText(e, "Nothing was saved.") });
    }
  };

  const test = async () => {
    if (!valid || !who.officer) return;
    setMsg(null);
    setTested(null);
    setTesting(true);
    try {
      setTested(await bridgeApi.testNmea({ ...form, enabled: true, host: form.host.trim(), device: form.device.trim(), officer_id: who.officer.user_id, pin: who.pin }));
    } catch (e) {
      setMsg({ ok: false, text: failText(e, "The test could not run.") });
    } finally {
      setTesting(false);
    }
  };

  const forced = !!v?.override.active;
  const toggleForce = async () => {
    if (!crew.officer) return;
    setMsg(null);
    try {
      await override.mutateAsync({ officerId: crew.officer.user_id, active: !forced });
    } catch (e) {
      setMsg({ ok: false, text: failText(e, "Nothing was changed.") });
    }
  };

  const s = v?.status;
  const connected = !!s && !forced && s.state === "receiving";
  const [stateLabel] = s ? STATE[s.state] : ["–", "info" as Tone];
  const target = v
    ? v.config.kind === "serial"
      ? `${v.config.device || "–"} at ${v.config.baud} baud`
      : v.config.kind === "udp"
        ? `listening on UDP port ${v.config.port}`
        : `${v.config.host || "–"}:${v.config.port}`
    : "–";
  const rows: [string, string][] = s && v
    ? [
        ["Source", KINDS.find(([k]) => k === v.config.kind)![1]],
        ["Address", target],
        ["State", stateLabel],
        ["Last data received", s.last_line_at ? `${formatAge(s.last_line_at, new Date())} ago` : "never since the feed started"],
        ["Sentences", `${s.lines} received, ${s.used} used, ${s.rejected} rejected (checksum or bad value)`],
        ["Drafts get", s.reason ? `${s.nav_status}: ${s.reason}` : s.nav_status],
      ]
    : [];

  return (
    <Card>
      <CardHeader icon={<CompassIcon />} title="NMEA feed" action={s && <Tag tone={forced ? "alarm" : connected ? "ok" : "caution"}>{forced ? "Manual entry only" : connected ? "Connected" : "Disconnected"}</Tag>} />
      <div className="flex flex-col gap-3 px-4 pb-4">
        {q.isError && <p className="text-sm text-alarm">The ship server does not answer on /v1/nmea.</p>}
        {!editing ? (
          <>
            <dl className="grid grid-cols-[11rem_minmax(0,1fr)] items-baseline gap-y-1.5 rounded border border-line bg-surface px-3 py-2 text-sm">
              {rows.map(([k, val]) => (
                <div key={k} className="contents">
                  <dt className="text-label uppercase text-muted">{k}</dt>
                  <dd className="break-words text-ink">{val}</dd>
                </div>
              ))}
            </dl>
            <div className={`flex flex-col gap-3 rounded border p-3 ${forced ? "border-alarm" : "border-line"}`}>
              <p className="text-sm text-ink">
                {forced
                  ? `Sensor data is cut off by ${v?.override.by ?? "an officer"}. Drafts take no position, course or speed from the feed; type the position under Voyage.`
                  : "Sensor or GPS wrong? Cut the feed off at once: drafts then take no NMEA value and everything is entered by hand."}
              </p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <OfficerSelect state={crew} label="Officer" />
                <div className="flex items-end">
                  <button type="button" role="switch" aria-checked={forced} disabled={!crew.officer || override.isPending} onClick={() => void toggleForce()} className={`${forced ? buttonSecondary : buttonPrimary} w-full px-5 disabled:opacity-50`}>
                    {forced ? "Restore sensor data" : "Disable Sensor Data / Force Manual Entry"}
                  </button>
                </div>
              </div>
            </div>
            {s?.source_error && <p className="break-words text-sm text-alarm">Source: {s.source_error}</p>}
            {v?.from_environment && <p className="text-xs text-muted">Set by the installation (PELORUS_NMEA). Saving here replaces it.</p>}
            {v?.updated_by && <p className="text-xs text-muted">Last saved by {v.updated_by}.</p>}
            <p className="text-xs text-muted">Sensors only fill drafts. Nothing from the feed is a record until an officer signs it.</p>
            {v && v.recent.length > 0 && (
              <div className="flex flex-col gap-1">
                <span className="text-label uppercase text-muted">Latest sentences</span>
                <pre aria-label="Latest sentences" className="max-h-48 overflow-auto rounded border border-line bg-surface p-3 font-mono text-xs text-ink">
                  {v.recent.map((l) => l.text).join("\n")}
                </pre>
              </div>
            )}
            <div>
              <button type="button" disabled={!v} className={`${buttonSecondary} px-5`} onClick={() => { setMsg(null); setEditing(true); }}>
                Edit NMEA feed
              </button>
            </div>
          </>
        ) : (
          <form
            aria-label="NMEA feed"
            className="flex flex-col gap-3"
            onSubmit={(ev) => {
              ev.preventDefault();
              void submit();
            }}
          >
            <label className="flex min-h-touch items-center gap-3 text-sm text-ink">
              <input type="checkbox" checked={form.enabled} onChange={(ev) => setForm((f) => ({ ...f, enabled: ev.target.checked }))} className="h-5 w-5" />
              Read navigation data from a sensor feed
            </label>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Source">
                <select
                  value={form.kind}
                  onChange={(ev) => {
                    const kind = ev.target.value as NmeaKind;
                    setForm((f) => ({ ...f, kind, port: DEFAULT_PORT[kind] }));
                  }}
                  className={INPUT}
                >
                  {KINDS.map(([k, label]) => (
                    <option key={k} value={k}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
              {(form.kind === "tcp" || form.kind === "signalk" || form.kind === "signalk_ws") && (
                <Field label="Host" hint="Multiplexer or Signal K server on the ship's network.">
                  <input value={form.host} maxLength={253} onChange={(ev) => setForm((f) => ({ ...f, host: ev.target.value }))} placeholder="192.168.1.50" className={`${INPUT} font-mono`} />
                </Field>
              )}
              {form.kind !== "serial" && (
                <Field label="Port" hint={form.kind === "udp" ? "Port the multiplexer broadcasts to (usually 10110)." : undefined}>
                  <input
                    inputMode="numeric"
                    value={Number.isNaN(form.port) ? "" : String(form.port)}
                    onChange={(ev) => setForm((f) => ({ ...f, port: ev.target.value === "" ? NaN : Number(ev.target.value.replace(/\D/g, "")) }))}
                    className={`${INPUT} font-mono`}
                  />
                </Field>
              )}
              {form.kind === "serial" && (
                <>
                  <Field label="Device" hint="The port as the ship server sees it, e.g. /dev/ttyUSB0.">
                    <input value={form.device} maxLength={120} onChange={(ev) => setForm((f) => ({ ...f, device: ev.target.value }))} placeholder="/dev/ttyUSB0" className={`${INPUT} font-mono`} />
                  </Field>
                  <Field label="Baud rate" hint="NMEA 0183 is 4800; AIS and fast talkers 38400.">
                    <select value={form.baud} onChange={(ev) => setForm((f) => ({ ...f, baud: Number(ev.target.value) }))} className={`${INPUT} font-mono`}>
                      {BAUD_CHOICES.map((b) => (
                        <option key={b} value={b}>
                          {b}
                        </option>
                      ))}
                    </select>
                  </Field>
                </>
              )}
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <OfficerSelect state={who} label="Master" />
              <PinField state={who} />
            </div>
            {tested && (
              <div role="status" className={`flex flex-col gap-1 rounded-xl border p-3 text-sm ${tested.ok ? "border-ok text-ok" : "border-alarm text-alarm"}`}>
                <span>
                  {tested.ok ? "Data is arriving" : "No data"}: {tested.lines} sentences, {tested.used} used, {tested.rejected} rejected
                  {tested.error ? ` (${tested.error})` : ""}.
                </span>
                {tested.sample.length > 0 && <pre className="overflow-auto font-mono text-xs text-ink">{tested.sample.join("\n")}</pre>}
              </div>
            )}
            <div className="flex flex-wrap gap-3">
              <button type="submit" disabled={!valid || save.isPending} className={`${buttonPrimary} px-5 disabled:opacity-50`}>
                {save.isPending ? "Saving…" : "Save and restart feed"}
              </button>
              <button type="button" disabled={!valid || !form.enabled || testing} className={`${buttonSecondary} px-5 disabled:opacity-50`} onClick={() => void test()}>
                {testing ? "Testing…" : "Test Connection"}
              </button>
              <button type="button" className={`${buttonSecondary} px-5`} onClick={() => { setEditing(false); setTested(null); }}>
                Cancel
              </button>
            </div>
          </form>
        )}
        {msg && (
          <p role="status" className={`text-sm ${msg.ok ? "text-ok" : "text-alarm"}`}>
            {msg.text}
          </p>
        )}
      </div>
    </Card>
  );
}
