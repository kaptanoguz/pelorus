import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { AccountLocked, PinRejected, ShipServerUnreachable, SignRefused, StaleRevision } from "../api/client";
import { bridgeApi, pagesKey, pendingKey, useCountersignPage, useCrew, useSignEntry, useSigningPolicy } from "../api/queries";
import type { Book, CrewMember, LogEntry, LogbookPage, QueuedEntry, Rank, SignerRole } from "../api/types";
import { formatClock, formatLogDate, formatZoneDescription } from "../lib/format";
import { XIcon } from "./icons";
import { ModalFrame, buttonPrimary, buttonSecondary } from "./ui";

export const PIN_MIN = 4;
export const PIN_MAX = 6;

export const RANK_LABEL: Record<Rank, string> = {
  master: "Master",
  chief_officer: "Chief Officer",
  second_officer: "Second Officer",
  third_officer: "Third Officer",
  chief_engineer: "Chief Engineer",
  second_engineer: "Second Engineer",
  third_engineer: "Third Engineer",
  fourth_engineer: "Fourth Engineer",
  electro_technical_officer: "ETO",
  cadet: "Cadet",
  rating: "Rating",
  office_staff: "Office",
};

const ROLE_LABEL: Record<SignerRole, string> = {
  master: "Master",
  oow: "OOW",
  chief_engineer: "Chief Engineer",
  duty_engineer: "Duty Engineer",
};

export const BOOK_LABEL: Record<Book, string> = {
  deck: "Deck log",
  engine: "Engine log",
  orb_part_i: "Oil Record Book Part I",
  orb_part_ii: "Oil Record Book Part II",
  garbage: "Garbage Record Book",
  ballast_water: "Ballast Water Record Book",
  annex_vi: "Annex VI records",
  cargo_record: "Cargo Record Book",
  compass: "Compass Observation Book",
  radar: "Radar Log Book",
  gmdss: "GMDSS Radio Log Book",
};

interface EntryTarget {
  entryId: string;
  /** The revision the officer is reading. If the entry has moved on, the ship server signs nothing (409). */
  currentRevision: number;
  /** For the dialog header: title, book, code, time. */
  entry: LogEntry;
  onSigned?: (signed: QueuedEntry) => void;
}

interface PageTarget {
  /** Countersign mode: the page as read. The master is offered; on the engine log the chief engineer too. */
  page: LogbookPage;
  onCountersigned?: (page: LogbookPage) => void;
}

type Props = (EntryTarget | PageTarget) & {
  /** Preselected signer, normally the officer on watch. */
  defaultSignerId?: string | null;
  onClose: () => void;
};

type Problem = { tone: "caution" | "alarm"; text: string; reload?: boolean };

function problem(e: unknown, signer: CrewMember | undefined, now: Date, isPage: boolean): Problem {
  const what = isPage ? "page" : "entry";
  const done = isPage ? "countersigned" : "signed";
  if (e instanceof StaleRevision) {
    return {
      tone: "caution",
      text: `This ${what} changed after you opened it. Nothing was ${done}. Reload it and read it again.`,
      reload: true,
    };
  }
  if (e instanceof PinRejected) {
    if (e.attemptsLeft == null) return { tone: "caution", text: "PIN not accepted." };
    const n = e.attemptsLeft;
    return { tone: "caution", text: `PIN not accepted. ${n} ${n === 1 ? "attempt" : "attempts"} left before signing is locked.` };
  }
  if (e instanceof AccountLocked) {
    const who = signer ? ` for ${signer.name}` : "";
    if (!e.lockedUntil) return { tone: "alarm", text: `Too many wrong PINs. Signing${who} is locked for 5 minutes.` };
    const min = Math.max(1, Math.ceil((e.lockedUntil.getTime() - now.getTime()) / 60_000));
    return {
      tone: "alarm",
      text: `Too many wrong PINs. Signing${who} is locked until ${formatClock(e.lockedUntil).slice(0, 5)} Z (${min} min). Another officer can sign meanwhile.`,
    };
  }
  if (e instanceof SignRefused) return { tone: "alarm", text: e.message };
  if (e instanceof ShipServerUnreachable) {
    return { tone: "alarm", text: `Ship server unreachable. The ${what} is not ${done}; try again when the link is back.` };
  }
  return { tone: "alarm", text: `${isPage ? "Countersigning" : "Signing"} failed. The ${what} is not ${done}.` };
}

/**
 * Signing dialog. The signer is picked from the crew enrolled on board (only
 * those whose role may sign this book) and enters a 4-6 digit PIN. The ship
 * server checks the PIN and the role and writes the signature; nothing is
 * checked in the browser and nothing is queued offline. A signed revision is
 * locked; a later change is a correction with a new signature.
 *
 * With `page` it is the countersignature of a book page: crew holding the
 * master role are offered (and the chief engineer on the engine log), and the
 * ship server writes a PageCountersigned event over the signatures on the page.
 */
/** Who may countersign a page of this book (core countersign.COUNTERSIGN_ROLES). */
export function countersignRoles(book: Book): SignerRole[] {
  return book === "engine" ? ["master", "chief_engineer"] : ["master"];
}

export function PinSignatureModal(props: Props) {
  const { defaultSignerId, onClose } = props;
  const page = "page" in props ? props.page : null;
  const book = page ? page.book_type : (props as EntryTarget).entry.book;
  const crew = useCrew();
  const policy = useSigningPolicy();
  const sign = useSignEntry();
  const countersign = useCountersignPage();
  const client = useQueryClient();
  const [signerId, setSignerId] = useState<string | null>(defaultSignerId ?? null);
  const [pin, setPin] = useState("");
  const [error, setError] = useState<Problem | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const busy = sign.isPending || countersign.isPending;

  const signers = useMemo(() => {
    const allowed = new Set<SignerRole>(page ? countersignRoles(book) : (policy.data?.book_roles[book] ?? []));
    return (crew.data ?? []).filter((m) => m.active && m.roles.some((r) => allowed.has(r)));
  }, [crew.data, policy.data, book, page]);
  const signer = signers.find((m) => m.user_id === signerId);
  const valid = !!signer && pin.length >= PIN_MIN && pin.length <= PIN_MAX;

  useEffect(() => input.current?.focus(), []);

  // Normally one master on board: preselect them.
  useEffect(() => {
    const only = signers.length === 1 ? signers[0] : undefined;
    if (page && !signerId && only) setSignerId(only.user_id);
  }, [page, signerId, signers]);

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const press = (d: string) => {
    setError(null);
    setPin((p) => (p.length < PIN_MAX ? p + d : p));
    input.current?.focus();
  };

  const submit = async () => {
    if (!valid || busy || !signer) return;
    setError(null);
    try {
      if (page) {
        const after = await countersign.mutateAsync({
          book_type: page.book_type,
          date: page.date,
          utc_offset_min: page.utc_offset_min,
          master_id: signer.user_id,
          pin,
          entries: page.entries.map((e) => ({ entry_id: e.entry_id, revision: e.revision })),
        });
        (props as PageTarget).onCountersigned?.(after);
      } else {
        const { entryId, currentRevision, onSigned } = props as EntryTarget;
        const signed = await sign.mutateAsync({ entry_id: entryId, revision: currentRevision, signer_id: signer.user_id, pin });
        onSigned?.(signed);
      }
      onClose();
    } catch (err) {
      setError(problem(err, signer, new Date(), !!page));
      setPin("");
      input.current?.focus();
    }
  };

  const reload = () => {
    void client.invalidateQueries({ queryKey: page ? pagesKey : pendingKey });
    onClose();
  };

  const key =
    "min-h-[4.5rem] rounded-xl border border-line bg-raised font-mono text-2xl font-medium text-ink active:bg-line disabled:opacity-40";

  return (
    <ModalFrame labelledBy="sign-title">
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h2 id="sign-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
            {page ? "Countersign page" : "Sign entry"}
          </h2>
          {page ? (
            <>
              <p className="text-lg font-semibold text-ink">{BOOK_LABEL[page.book_type]}</p>
              <p className="font-mono text-sm text-muted">
                {formatLogDate(page.date)} · {formatZoneDescription(page.utc_offset_min)} · {page.entries.length}{" "}
                signed {page.entries.length === 1 ? "entry" : "entries"}
              </p>
            </>
          ) : (
            <EntryHeading {...(props as EntryTarget)} />
          )}
        </div>
        <button
          type="button"
          aria-label="Close"
          onClick={onClose}
          disabled={busy}
          className="flex min-h-touch min-w-touch items-center justify-center rounded-xl text-muted hover:text-ink"
        >
          <XIcon />
        </button>
      </div>

      <fieldset className="flex flex-col gap-2" disabled={busy}>
        <legend className="mb-2 text-xs font-medium uppercase tracking-[0.06em] text-muted">
          {page ? (book === "engine" ? "Master or chief engineer" : "Master") : "Signing officer"}
        </legend>
        {crew.isPending || policy.isPending ? (
          <p className="text-sm text-muted">Loading crew…</p>
        ) : crew.isError || policy.isError ? (
          <p role="alert" className="text-sm font-medium text-alarm">
            Crew list unavailable from the ship server. The {page ? "page cannot be countersigned" : "entry cannot be signed"}{" "}
            now.
          </p>
        ) : signers.length === 0 ? (
          <p className="text-sm text-muted">
            {page ? (book === "engine" ? "No master or chief engineer is enrolled on board." : "No master is enrolled on board.") : `No crew member enrolled on board may sign the ${book} book.`}
          </p>
        ) : (
          <div className="flex flex-col gap-2">
            {signers.map((m) => (
              <label
                key={m.user_id}
                className="flex min-h-touch cursor-pointer items-center gap-3 rounded-xl border border-line bg-raised px-4 has-[:checked]:border-accent"
              >
                <input
                  type="radio"
                  name="signer"
                  value={m.user_id}
                  checked={signerId === m.user_id}
                  onChange={() => {
                    setSignerId(m.user_id);
                    setError(null);
                  }}
                  className="h-5 w-5 accent-accent"
                />
                <span className="text-sm text-ink">
                  <span className="font-semibold">{m.name}</span>, {RANK_LABEL[m.rank]}
                  <span className="text-muted"> · {m.roles.map((r) => ROLE_LABEL[r]).join(", ")}</span>
                </span>
              </label>
            ))}
          </div>
        )}
        <span className="text-xs leading-relaxed text-muted">
          {page
            ? "Countersigning records your review of every signed entry on this page. A later correction is not blocked; the page then shows your countersignature as out of date until you countersign again."
            : `Signing locks revision ${(props as EntryTarget).currentRevision}. A later change is a correction with its own signature; the signed values stay readable.`}
        </span>
      </fieldset>

      {bridgeApi.isDemo && (
        <p className="rounded-xl bg-caution/10 px-4 py-3 text-xs leading-relaxed text-caution">
          Demo data: this screen is not connected to the ship server, so nothing can be {page ? "countersigned" : "signed"}. A
          PIN is only ever checked by the ship server.
        </p>
      )}

      <form
        onSubmit={(ev) => {
          ev.preventDefault();
          void submit();
        }}
        className="flex flex-col gap-4"
      >
        <label htmlFor="sign-pin" className="text-xs font-medium uppercase tracking-[0.06em] text-muted">
          PIN ({PIN_MIN}–{PIN_MAX} digits)
        </label>
        <input
          id="sign-pin"
          ref={input}
          type="password"
          inputMode="numeric"
          autoComplete="off"
          pattern={`\\d{${PIN_MIN},${PIN_MAX}}`}
          maxLength={PIN_MAX}
          value={pin}
          disabled={busy}
          onChange={(ev) => {
            setError(null);
            setPin(ev.target.value.replace(/\D/g, "").slice(0, PIN_MAX));
          }}
          className="min-h-touch-lg rounded-xl border border-line bg-canvas px-4 text-center font-mono text-3xl tracking-[0.6em] text-ink"
        />

        {error && (
          <div
            role="alert"
            className={`flex flex-col gap-3 rounded-xl px-4 py-3 text-sm font-medium ${
              error.tone === "alarm" ? "bg-alarm/10 text-alarm" : "bg-caution/10 text-caution"
            }`}
          >
            <span>{error.text}</span>
            {error.reload && (
              <button type="button" onClick={reload} className={`${buttonSecondary} self-start`}>
                Reload {page ? "page" : "entry"}
              </button>
            )}
          </div>
        )}

        {/* On-screen keypad: tablets on a rolling ship, gloves. */}
        <div className="grid grid-cols-3 gap-3">
          {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => (
            <button key={d} type="button" className={key} disabled={busy} onClick={() => press(d)}>
              {d}
            </button>
          ))}
          <button
            type="button"
            className={`${key} font-sans text-base`}
            disabled={busy}
            onClick={() => {
              setPin("");
              setError(null);
            }}
          >
            Clear
          </button>
          <button type="button" className={key} disabled={busy} onClick={() => press("0")}>
            0
          </button>
          <button
            type="button"
            aria-label="Delete last digit"
            className={`${key} font-sans text-xl`}
            disabled={busy}
            onClick={() => setPin((p) => p.slice(0, -1))}
          >
            ⌫
          </button>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <button type="button" onClick={onClose} disabled={busy} className={buttonSecondary}>
            Cancel
          </button>
          <button type="submit" disabled={!valid || busy} className={buttonPrimary}>
            {page ? (busy ? "Countersigning…" : "Countersign") : busy ? "Signing…" : "Sign"}
          </button>
        </div>
      </form>
    </ModalFrame>
  );
}

function EntryHeading({ entry, currentRevision }: EntryTarget) {
  return (
    <>
      <p className="text-lg font-semibold text-ink">{entry.title}</p>
      <p className="font-mono text-sm text-muted">
        {formatClock(new Date(entry.occurred_at))}Z · {entry.book} · {entry.entry_code} · rev {currentRevision}
      </p>
    </>
  );
}
