import { useState } from "react";
import type { Book, FleetApi } from "../api/fleet";
import { printPdf, savePdf } from "../lib/pdf";

// "Save as PDF" and "Print" for one book (the same inspector PDF the ship
// draws, rebuilt by the office server from its mirror) or, with book = null,
// for the inspection package. Read-only: the office only asks for a document.

interface Props {
  api: FleetApi;
  vesselId: string;
  book: Book | null;
  from: string;
  to: string;
  utcOffsetMin: number;
  disabled?: boolean;
  /** Label of the thing being exported, e.g. "Deck Log". */
  label: string;
}

export function PdfButtons({ api, vesselId, book, from, to, utcOffsetMin, disabled, label }: Props) {
  const [busy, setBusy] = useState<"save" | "print" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(kind: "save" | "print") {
    setBusy(kind);
    setError(null);
    try {
      const file = await api.getPdf({ vesselId, book, from, to, utcOffsetMin });
      if (kind === "save") savePdf(file.blob, file.filename);
      else printPdf(file.blob);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not make the PDF");
    } finally {
      setBusy(null);
    }
  }

  const btn =
    "h-9 rounded-md border border-line bg-surface px-3 text-sm font-medium text-ink hover:border-accent disabled:cursor-not-allowed disabled:opacity-50";
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-2">
        <button type="button" className={btn} disabled={disabled || busy !== null} onClick={() => run("save")} aria-label={`Save ${label} as PDF`}>
          {busy === "save" ? "Preparing PDF…" : "Save as PDF"}
        </button>
        <button type="button" className={btn} disabled={disabled || busy !== null} onClick={() => run("print")} aria-label={`Print ${label}`}>
          {busy === "print" ? "Preparing…" : "Print"}
        </button>
      </div>
      {error && (
        <p role="alert" className="max-w-sm text-right text-xs text-alarm">
          {error}
        </p>
      )}
    </div>
  );
}
