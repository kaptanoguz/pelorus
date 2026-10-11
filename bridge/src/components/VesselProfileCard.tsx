import { useEffect, useState } from "react";
import { useSaveVesselProfile, useVesselProfile } from "../api/queries";
import { formatZoneDescription } from "../lib/format";
import { INPUT, OfficerSelect, PinField, failText, useOfficerPin } from "./OfficerPin";
import { GearIcon } from "./icons";
import { Card, CardHeader, buttonPrimary, buttonSecondary } from "./ui";

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-label uppercase text-muted">
      {label}
      {children}
      {hint && <span className="text-xs font-normal normal-case tracking-normal">{hint}</span>}
    </label>
  );
}

/** Ship's time as a signed number of hours, e.g. 3 or 5.5. */
const hoursOf = (min: number) => String(min / 60);

/**
 * The ship's name and particulars. Anyone reads them; the master changes them with their PIN. They head every
 * inspector PDF and the bridge. The IMO number is the identity of the record chain and is fixed at installation.
 */
export function VesselProfileCard() {
  const q = useVesselProfile();
  const save = useSaveVesselProfile();
  const who = useOfficerPin("master");
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ name: "", flag: "", vessel_type: "", call_sign: "", port_of_registry: "", mmsi: "", offsetH: "0" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const p = q.data;

  useEffect(() => {
    if (p && !editing)
      setForm({ name: p.name, flag: p.flag, vessel_type: p.vessel_type, call_sign: p.call_sign, port_of_registry: p.port_of_registry, mmsi: p.mmsi, offsetH: hoursOf(p.ship_time_offset_min) });
  }, [p, editing]);

  const offsetMin = Math.round(Number(form.offsetH.replace(",", ".")) * 60);
  const offsetOk = form.offsetH.trim() !== "" && Number.isFinite(offsetMin) && Math.abs(offsetMin) <= 14 * 60;
  const valid = form.name.trim().length > 0 && /^(\d{9})?$/.test(form.mmsi.trim()) && offsetOk && who.complete;
  const set = (k: keyof typeof form) => (ev: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: ev.target.value }));

  const submit = async () => {
    if (!valid || !who.officer) return;
    setMsg(null);
    try {
      await save.mutateAsync({
        officer_id: who.officer.user_id,
        pin: who.pin,
        name: form.name.trim(),
        flag: form.flag.trim(),
        vessel_type: form.vessel_type.trim(),
        call_sign: form.call_sign.trim(),
        port_of_registry: form.port_of_registry.trim(),
        mmsi: form.mmsi.trim(),
        ship_time_offset_min: offsetMin,
      });
      who.setPin("");
      setEditing(false);
      setMsg({ ok: true, text: "Vessel details saved." });
    } catch (e) {
      who.setPin("");
      setMsg({ ok: false, text: failText(e, "Nothing was saved.") });
    }
  };

  const rows: [string, string][] = p
    ? [
        ["Name", p.name],
        ["IMO number", p.imo],
        ["Flag", p.flag || "–"],
        ["Type", p.vessel_type || "–"],
        ["Call sign", p.call_sign || "–"],
        ["Port of registry", p.port_of_registry || "–"],
        ["MMSI", p.mmsi || "–"],
        ["Ship's time", formatZoneDescription(p.ship_time_offset_min)],
      ]
    : [];

  return (
    <Card>
      <CardHeader icon={<GearIcon />} title="Vessel" />
      <div className="flex flex-col gap-3 px-4 pb-4">
        {!editing ? (
          <>
            <dl className="grid grid-cols-[11rem_minmax(0,1fr)] items-baseline gap-y-1.5 rounded border border-line bg-surface px-3 py-2 text-sm">
              {rows.map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-label uppercase text-muted">{k}</dt>
                  <dd className="break-words text-ink">{v}</dd>
                </div>
              ))}
            </dl>
            {p?.updated_by && <p className="text-xs text-muted">Last saved by {p.updated_by}.</p>}
            <div>
              <button type="button" disabled={!p} className={`${buttonSecondary} px-5`} onClick={() => { setMsg(null); setEditing(true); }}>
                Edit vessel details
              </button>
            </div>
          </>
        ) : (
          <form
            aria-label="Vessel details"
            className="flex flex-col gap-3"
            onSubmit={(ev) => {
              ev.preventDefault();
              void submit();
            }}
          >
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Name">
                <input value={form.name} maxLength={80} onChange={set("name")} className={INPUT} />
              </Field>
              <Field label="IMO number" hint="Fixed: the record chain is tied to it.">
                <input value={p?.imo ?? ""} readOnly className={`${INPUT} font-mono`} />
              </Field>
              <Field label="Flag">
                <input value={form.flag} maxLength={40} onChange={set("flag")} placeholder="TUR" className={INPUT} />
              </Field>
              <Field label="Type">
                <input value={form.vessel_type} maxLength={60} onChange={set("vessel_type")} placeholder="Bulk carrier" className={INPUT} />
              </Field>
              <Field label="Call sign">
                <input value={form.call_sign} maxLength={12} onChange={set("call_sign")} className={INPUT} />
              </Field>
              <Field label="Port of registry">
                <input value={form.port_of_registry} maxLength={60} onChange={set("port_of_registry")} className={INPUT} />
              </Field>
              <Field label="MMSI" hint="Nine digits, printed on the GMDSS log.">
                <input inputMode="numeric" value={form.mmsi} maxLength={9} onChange={set("mmsi")} className={`${INPUT} font-mono`} />
              </Field>
              <Field label="Ship's time, hours from UTC" hint="Turkey: 3. West of Greenwich: negative.">
                <input inputMode="decimal" value={form.offsetH} onChange={set("offsetH")} className={`${INPUT} font-mono`} />
              </Field>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <OfficerSelect state={who} label="Master" />
              <PinField state={who} />
            </div>
            <div className="flex flex-wrap gap-3">
              <button type="submit" disabled={!valid || save.isPending} className={`${buttonPrimary} px-5 disabled:opacity-50`}>
                {save.isPending ? "Saving…" : "Save"}
              </button>
              <button type="button" className={`${buttonSecondary} px-5`} onClick={() => setEditing(false)}>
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
