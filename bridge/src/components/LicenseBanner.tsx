import { useLicenseStatus } from "../api/queries";

/**
 * Licence state of the ship server. Read-only mode closes new records and signatures only:
 * the log stays readable and inspector PDFs stay available (watermarked UNLICENSED COPY).
 * Silent while the licence is fine or the status cannot be read.
 */
export function LicenseBanner() {
  const { data } = useLicenseStatus();
  if (!data || data.state === "active") return null;
  if (data.state === "bypass") {
    return (
      <div role="alert" className="border-b border-alarm bg-alarm/15 px-5 py-2 text-sm font-semibold text-alarm">
        LICENCE BYPASS (dev). No licence is being checked; this copy is not for a ship.
      </div>
    );
  }
  if (!data.writable) {
    return (
      <div role="alert" className="border-b border-alarm bg-alarm/15 px-5 py-2 text-sm text-alarm">
        <strong className="tracking-wide">READ-ONLY.</strong> {data.message} New entries and signatures are closed; the
        log and inspector PDFs stay available. Contact the licensor to restore entry.
        {data.clock_rollback && " The system clock is earlier than records already on board; check it."}
      </div>
    );
  }
  return (
    <div role="status" className="border-b border-line bg-caution/10 px-5 py-1.5 text-xs text-caution">
      {data.message}
      {data.clock_rollback && " The system clock is earlier than records already on board; check it."}
    </div>
  );
}
