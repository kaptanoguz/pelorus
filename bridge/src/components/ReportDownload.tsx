import { useState } from "react";
import { bridgeApi, useBridgeStatus } from "../api/queries";
import type { Book } from "../api/types";
import { shipDate } from "../lib/format";
import { useNow } from "../lib/useNow";
import { INPUT, OfficerSelect, PinField, failText, useOfficerPin } from "./OfficerPin";
import { BOOK_LABEL } from "./PinSignatureModal";
import { ChartIcon } from "./icons";
import { Card, CardHeader, buttonSecondary } from "./ui";

/** The books that have an inspector layout on the ship server (annex_vi has none). */
export const REPORT_BOOKS: Book[] = ["deck", "engine", "orb_part_i", "orb_part_ii", "garbage", "ballast_water", "cargo_record", "compass", "radar", "gmdss"];

/**
 * Download the inspector PDF of one book for a period. The ship server asks for a crew member's PIN instead
 * of a station token: the operator picks their name and types their PIN, like everywhere else on the bridge.
 */
export function ReportDownload({ defaultBook = "deck" }: { defaultBook?: Book }) {
  const now = useNow();
  const offset = useBridgeStatus().data?.vessel.ship_time_offset_min ?? 0;
  const today = shipDate(now, offset);
  const who = useOfficerPin();
  const [book, setBook] = useState<Book>(defaultBook);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const start = from || today;
  const end = to || today;
  const valid = who.complete && start <= end;

  const submit = async () => {
    if (!valid || !who.officer || busy) return;
    setBusy(true);
    setMsg(null);
    try {
      const { blob, filename } = await bridgeApi.downloadReport({ book, from: start, to: end, tz: offset, officer_id: who.officer.user_id, pin: who.pin });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
      setMsg({ ok: true, text: `${filename} downloaded.` });
    } catch (e) {
      setMsg({ ok: false, text: failText(e, "No PDF was made.") });
    } finally {
      who.setPin("");
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader icon={<ChartIcon />} title="Inspector export (PDF)" />
      <form
        aria-label="Download report"
        className="flex flex-col gap-3 px-5 pb-5"
        onSubmit={(ev) => {
          ev.preventDefault();
          void submit();
        }}
      >
        <p className="text-sm text-muted">Sealed, chained pages for the chosen days (ship's date). Only signed entries are included in the official report. Choose your name and enter your PIN to download.</p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <label className="flex flex-col gap-1 text-label uppercase text-muted">
            Book
            <select value={book} onChange={(ev) => setBook(ev.target.value as Book)} className={INPUT}>
              {REPORT_BOOKS.map((b) => (
                <option key={b} value={b}>
                  {BOOK_LABEL[b]}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-label uppercase text-muted">
            From
            <input type="date" value={start} onChange={(ev) => setFrom(ev.target.value)} className={INPUT} />
          </label>
          <label className="flex flex-col gap-1 text-label uppercase text-muted">
            To
            <input type="date" value={end} onChange={(ev) => setTo(ev.target.value)} className={INPUT} />
          </label>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <OfficerSelect state={who} label="Requested by" />
          <PinField state={who} />
        </div>
        <div>
          <button type="submit" disabled={!valid || busy} className={`${buttonSecondary} w-full px-5 sm:w-auto`}>
            {busy ? "Making the PDF…" : "Generate PDF"}
          </button>
        </div>
        {msg && (
          <p role="status" className={`text-sm ${msg.ok ? "text-ok" : "text-alarm"}`}>
            {msg.text}
          </p>
        )}
      </form>
    </Card>
  );
}
