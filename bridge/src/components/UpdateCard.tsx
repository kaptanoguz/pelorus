import { useEffect, useRef, useState } from "react";
import { useCheckForUpdate, useInstallUpdate, useUpdateStatus } from "../api/queries";
import { OfficerSelect, PinField, failText, useOfficerPin } from "./OfficerPin";
import { GearIcon } from "./icons";
import { Card, CardHeader, Tag, buttonPrimary, buttonSecondary } from "./ui";

/**
 * Software update. Anyone checks; the Master installs with their PIN. The ship server backs up its database and
 * hands over to the updater service, which swaps the images and restarts the server, so for a minute the server
 * does not answer: the card keeps asking and says so. When the new version is running the page is reloaded to
 * load the new screens.
 */
export function UpdateCard() {
  const [installing, setInstalling] = useState(false);
  const query = useUpdateStatus(installing);
  const check = useCheckForUpdate();
  const install = useInstallUpdate();
  const who = useOfficerPin("master");
  const [asking, setAsking] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const startedFrom = useRef<string | null>(null);
  const s = query.data;
  const unreachable = installing && query.isError;

  useEffect(() => {
    if (!installing || !s) return;
    if (s.state === "applying") return;
    // Finished one way or the other (or the server came back already running something else).
    if (s.state === "done" || (startedFrom.current && s.version !== startedFrom.current)) {
      setMsg({ ok: true, text: `Updated to ${s.version}. Reloading…` });
      const t = setTimeout(() => location.reload(), 1500);
      return () => clearTimeout(t);
    }
    setInstalling(false);
    if (s.state === "rolled_back" || s.state === "failed") setMsg({ ok: false, text: s.message ?? "The update was not installed." });
  }, [installing, s]);

  const submit = async () => {
    if (!who.officer || !who.complete) return;
    setMsg(null);
    startedFrom.current = s?.version ?? null;
    try {
      await install.mutateAsync({ officer_id: who.officer.user_id, pin: who.pin });
      who.setPin("");
      setAsking(false);
      setInstalling(true);
    } catch (e) {
      who.setPin("");
      setMsg({ ok: false, text: failText(e, "Nothing was installed.") });
    }
  };

  const a = s?.available;
  const busy = installing || s?.state === "applying";
  return (
    <Card>
      <CardHeader icon={<GearIcon />} title="Software update" />
      <div className="flex flex-col gap-3 px-4 pb-4">
        <dl className="grid grid-cols-[11rem_minmax(0,1fr)] items-baseline gap-y-1.5 rounded border border-line bg-surface px-3 py-2 text-sm">
          <dt className="text-label uppercase text-muted">Installed version</dt>
          <dd className="num">{s?.version ?? "–"}</dd>
          <dt className="text-label uppercase text-muted">Last checked</dt>
          <dd className="text-ink">{s?.checked_at ? new Date(s.checked_at).toLocaleString() : "not yet"}</dd>
        </dl>

        {busy && (
          <p role="status" className="rounded-lg bg-accent/10 px-3 py-2 text-sm text-ink">
            {unreachable || !s?.phase
              ? "Installing: the ship server is restarting. This takes about a minute; keep this page open."
              : `Installing ${s.target ?? ""}: ${s.phase.toLowerCase()}…`}
          </p>
        )}

        {!busy && s?.state === "up_to_date" && <Tag tone="ok">You have the latest version</Tag>}
        {!busy && s?.state === "unavailable" && <p className="text-sm text-muted">{s.message}</p>}
        {!busy && s?.state === "check_failed" && (
          <p role="alert" className="text-sm text-alarm">
            {s.message ?? "The update server could not be checked."}
          </p>
        )}

        {!busy && s?.state === "available" && a && (
          <div className="flex flex-col gap-3 rounded border border-line bg-raised/40 p-3">
            <p className="text-sm text-ink">
              <span className="font-medium">Version {a.version}</span> is available
              <span className="text-muted"> ({a.released_at.slice(0, 10)})</span>
            </p>
            {a.notes && <p className="whitespace-pre-line text-sm text-muted">{a.notes}</p>}
            {a.blocked ? (
              <p role="alert" className="text-sm text-caution">
                Cannot install this directly: {a.blocked}.
              </p>
            ) : !asking ? (
              <div>
                <button type="button" className={`${buttonPrimary} px-5`} onClick={() => { setMsg(null); setAsking(true); }}>
                  Install {a.version}
                </button>
              </div>
            ) : (
              <form
                aria-label="Install update"
                className="flex flex-col gap-3"
                onSubmit={(ev) => {
                  ev.preventDefault();
                  void submit();
                }}
              >
                <p className="text-sm text-muted">
                  The bridge is unavailable for about a minute. Your records are backed up first and stay as they are.
                </p>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <OfficerSelect state={who} label="Master" />
                  <PinField state={who} />
                </div>
                <div className="flex gap-3">
                  <button type="submit" disabled={!who.complete || install.isPending} className={`${buttonPrimary} px-5 disabled:opacity-50`}>
                    {install.isPending ? "Starting…" : "Install now"}
                  </button>
                  <button type="button" className={`${buttonSecondary} px-5`} onClick={() => setAsking(false)}>
                    Cancel
                  </button>
                </div>
              </form>
            )}
          </div>
        )}

        {!busy && (
          <div>
            <button type="button" disabled={check.isPending} className={`${buttonSecondary} px-5`} onClick={() => { setMsg(null); check.mutate(undefined, { onError: (e) => setMsg({ ok: false, text: failText(e, "Could not check.") }) }); }}>
              {check.isPending ? "Checking…" : "Check for updates"}
            </button>
          </div>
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
