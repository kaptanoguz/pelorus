import type { ReactNode } from "react";
import { AlertIcon, CheckIcon, HelpIcon, OffIcon, RefreshIcon } from "./icons";

/** Matte card: 1px border, rounded-xl, no blur. Cool grey canvas (day); deep navy (night). */
export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-xl border border-line bg-surface shadow-card ${className}`}>{children}</div>;
}

export function CardHeader({ icon, title, count, action }: { icon: ReactNode; title: string; count?: number; action?: ReactNode }) {
  return (
    <div className="mb-3 flex items-center gap-3 rounded-t-xl border-b border-line bg-raised/60 px-5 py-2.5">
      <span className="text-accent">{icon}</span>
      <h2 className="text-label uppercase text-ink">{title}</h2>
      {count !== undefined && (
        <span className="num min-w-[1.75rem] rounded border border-line bg-field px-2 py-0.5 text-center text-sm font-semibold shadow-inset">
          {count}
        </span>
      )}
      {action && <span className="ml-auto">{action}</span>}
    </div>
  );
}

export type Tone = "info" | "ok" | "caution" | "alarm" | "accent";

const TONE: Record<Tone, string> = {
  info: "border-info/40 bg-info/10 text-info",
  ok: "border-ok/50 bg-ok/10 text-ok",
  caution: "border-caution/50 bg-caution/15 text-caution",
  alarm: "border-alarm/50 bg-alarm/10 text-alarm",
  accent: "border-accent/50 bg-accent/15 text-accent",
};

export function Tag({ children, tone = "info" }: { children: ReactNode; tone?: Tone }) {
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 font-mono text-xs font-semibold uppercase tracking-wide ${TONE[tone]}`}>
      {children}
    </span>
  );
}

/** Checklist progress ring, percent in the middle. */
export function ProgressRing({ percent, size = 64 }: { percent: number; size?: number }) {
  const r = 26;
  const c = 2 * Math.PI * r;
  const p = Math.max(0, Math.min(100, percent));
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label={`${Math.round(p)}% done`}>
      <circle cx="32" cy="32" r={r} fill="none" strokeWidth="5" className="stroke-line" />
      <circle
        cx="32"
        cy="32"
        r={r}
        fill="none"
        strokeWidth="5"
        strokeLinecap="round"
        strokeDasharray={`${(p / 100) * c} ${c}`}
        transform="rotate(-90 32 32)"
        className={p >= 100 ? "stroke-ok" : "stroke-primary"}
      />
      <text x="32" y="37" textAnchor="middle" className="fill-ink-strong font-mono text-[14px] font-semibold tabular-nums">
        {Math.round(p)}%
      </text>
    </svg>
  );
}

/** Centered dialog over a dimmed dashboard (matte: no blur). */
export function ModalFrame({ labelledBy, children, wide = false, large = false, xl = false }: { labelledBy: string; children: ReactNode; wide?: boolean; large?: boolean; xl?: boolean }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/80 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        className={`flex max-h-full w-full ${xl ? "max-w-5xl" : large ? "max-w-3xl" : wide ? "max-w-lg" : "max-w-md"} flex-col gap-5 overflow-y-auto rounded-2xl border border-line-strong bg-surface p-6 shadow-card`}
      >
        {children}
      </div>
    </div>
  );
}

/**
 * Four button kinds. One Primary per screen: the main action (Day: solid
 * Safety Orange; Night: amber outline, no bright fill). Secondary is Maritime
 * Blue for normal actions, Ghost for the quiet ones, Danger for dismiss/reject.
 */
export const buttonBase =
  "inline-flex min-h-touch items-center justify-center gap-2 rounded-xl px-6 text-base font-semibold transition-colors duration-100 focus-visible:shadow-focus focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-40";
export const buttonPrimary = `${buttonBase} border border-accent bg-accent text-on-accent hover:brightness-110 active:brightness-90 night:bg-transparent night:text-accent night:hover:bg-accent/10 night:hover:brightness-100 night:active:bg-accent/20 night:active:brightness-100`;
export const buttonSecondary = `${buttonBase} border border-primary/60 bg-primary/10 text-primary hover:border-primary hover:bg-primary/20 active:bg-primary/30`;
export const buttonGhost = `${buttonBase} border border-transparent bg-transparent text-muted hover:border-line hover:bg-raised hover:text-ink active:bg-line/60`;
export const buttonDanger = `${buttonBase} border border-alarm/60 bg-alarm/10 text-alarm hover:border-alarm hover:bg-alarm/20 active:bg-alarm/30`;

/**
 * Entry fields (input, select, textarea) are recessed: darker `field` ground,
 * the crisp `line-strong` border and an inner shadow. Reading areas stay flat
 * `surface` with a hairline, so the officer can tell what can be typed into.
 * `fieldSurface` has no size; `fieldBase` adds the glove-sized height;
 * `fieldClass` is the full-width text input.
 */
export const fieldSurface =
  "rounded-xl border border-line-strong bg-field text-ink shadow-inset placeholder:text-muted/70 transition-colors duration-100 hover:border-primary/60 focus:border-primary focus:shadow-focus focus:outline-none disabled:cursor-not-allowed disabled:bg-raised disabled:text-muted disabled:shadow-none aria-[invalid=true]:border-alarm read-only:cursor-default read-only:border-line read-only:bg-raised read-only:text-muted read-only:shadow-none read-only:hover:border-line";
export const fieldBase = `min-h-touch ${fieldSurface}`;
export const fieldClass = `${fieldBase} w-full px-3 text-base`;

/**
 * A field the sensor feed fills when it is left empty: flat on the card (no inset) with a blue edge, against the
 * recessed `fieldSurface` of a value only the officer types. Typing into it still works and wins over the sensor.
 */
export const fieldSensorSurface =
  "rounded-xl border border-primary/50 bg-surface text-ink placeholder:text-primary/80 transition-colors duration-100 hover:border-primary focus:border-primary focus:bg-field focus:shadow-focus focus:outline-none disabled:cursor-not-allowed disabled:bg-raised disabled:text-muted aria-[invalid=true]:border-alarm read-only:cursor-default read-only:border-line read-only:bg-raised read-only:text-muted";
export const fieldSensorClass = `min-h-touch ${fieldSensorSurface} w-full px-3 text-base`;

// --- Status vocabulary ---------------------------------------------------------
// Every state is icon + colour + word, never colour alone.

export type Health = "ok" | "caution" | "alarm" | "unknown" | "syncing";

const HEALTH_TEXT: Record<Health, string> = { ok: "text-ok", caution: "text-caution", alarm: "text-alarm", unknown: "text-muted", syncing: "text-primary" };
const HEALTH_BADGE: Record<Health, string> = {
  ok: "border-ok/50 bg-ok/10",
  caution: "border-caution/50 bg-caution/10",
  alarm: "border-alarm/50 bg-alarm/10",
  unknown: "border-line bg-raised",
  syncing: "border-primary/40 bg-primary/10",
};
const HEALTH_BG: Record<Health, string> = { ok: "bg-ok", caution: "bg-caution", alarm: "bg-alarm animate-pulse motion-reduce:animate-none", unknown: "bg-muted", syncing: "bg-primary" };

export function StatusDot({ health, className = "" }: { health: Health; className?: string }) {
  return <span aria-hidden="true" className={`inline-block h-2.5 w-2.5 shrink-0 rounded-full ${HEALTH_BG[health]} ${className}`} />;
}

const HEALTH_ICON: Record<Health, ReactNode> = {
  ok: <CheckIcon size={16} />,
  caution: <AlertIcon size={16} />,
  alarm: <OffIcon size={16} />,
  unknown: <HelpIcon size={16} />,
  syncing: <RefreshIcon size={16} />,
};

/** Icon, colour and a word: ONLINE, DEGRADED, OFFLINE, UNKNOWN, SYNCING. */
export function StatusBadge({ health, children }: { health: Health; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-xs font-semibold uppercase tracking-wide ${HEALTH_BADGE[health]} ${HEALTH_TEXT[health]}`}>
      {HEALTH_ICON[health]}
      {children}
    </span>
  );
}

/** Label above a value; the value is the largest thing in the block. */
export function Metric({ label, children, unit, sub, className = "" }: { label: string; children: ReactNode; unit?: string; sub?: ReactNode; className?: string }) {
  return (
    <div className={`flex min-w-0 flex-col gap-1 ${className}`}>
      <span className="text-label uppercase text-muted">{label}</span>
      <span className="num text-2xl font-medium">
        {children}
        {unit && <span className="ml-1 text-sm font-normal text-muted">{unit}</span>}
      </span>
      {sub && <span className="text-xs text-muted">{sub}</span>}
    </div>
  );
}

/** One line of a technical list: label left, value right. */
export function DataRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-line py-2 text-sm last:border-b-0">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 break-words text-right text-ink">{children}</dd>
    </div>
  );
}

export function ProgressBar({ percent, label, tone = "accent" }: { percent: number; label: string; tone?: "accent" | "ok" | "caution" | "alarm" }) {
  const p = Math.max(0, Math.min(100, percent));
  const fill = { accent: "bg-accent", ok: "bg-ok", caution: "bg-caution", alarm: "bg-alarm" }[tone];
  return (
    <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(p)} className="h-3 w-full overflow-hidden rounded-sm border border-line bg-field">
      <div className={`h-full transition-[width] duration-300 ${fill}`} style={{ width: `${p}%` }} />
    </div>
  );
}

/** Two to four mutually exclusive choices, large enough for gloves. */
export function SegmentedControl<T extends string>({ label, options, value, onChange }: { label: string; options: { value: T; label: string }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex gap-1 rounded-xl border border-line-strong bg-field p-1 shadow-inset">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(o.value)}
            className={`min-h-[2.75rem] flex-1 rounded-lg px-3 text-sm font-medium transition-colors ${
              active ? "bg-surface text-accent shadow-card night:bg-transparent night:shadow-[inset_0_0_0_1px_currentColor]" : "text-muted hover:text-ink"
            }`}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

// --- Loading, empty, offline, error ---------------------------------------------

export function Skeleton({ className = "" }: { className?: string }) {
  return <div aria-hidden="true" className={`animate-pulse rounded bg-raised ${className}`} />;
}

export type StateKind = "loading" | "nodata" | "offline" | "unknown" | "error";

const STATE_HEAD: Record<StateKind, { word: string; health: Health }> = {
  loading: { word: "Loading", health: "syncing" },
  nodata: { word: "No data", health: "unknown" },
  offline: { word: "Offline", health: "alarm" },
  unknown: { word: "Unknown", health: "unknown" },
  error: { word: "Error", health: "alarm" },
};

/**
 * The one block for "nothing to show": LOADING, NO DATA, OFFLINE, UNKNOWN and ERROR are different
 * things and read differently. `lastKnown` is the age of what is still on screen elsewhere.
 */
export function StateBlock({ kind, title, detail, lastKnown, onRetry, className = "" }: { kind: StateKind; title: string; detail?: ReactNode; lastKnown?: string; onRetry?: () => void; className?: string }) {
  const head = STATE_HEAD[kind];
  return (
    <div role={kind === "error" || kind === "offline" ? "status" : undefined} className={`flex flex-col gap-2 rounded-xl border border-dashed border-line-strong px-4 py-4 ${className}`}>
      <StatusBadge health={head.health}>{head.word}</StatusBadge>
      <p className="text-sm font-medium text-ink">{title}</p>
      {kind === "loading" && (
        <div className="flex flex-col gap-2">
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-4 w-1/2" />
        </div>
      )}
      {detail && <p className="text-sm text-muted">{detail}</p>}
      {lastKnown && <p className="font-mono text-xs text-muted">Last known data: {lastKnown}</p>}
      {onRetry && (
        <button type="button" onClick={onRetry} className={`${buttonSecondary} min-h-[2.75rem] w-fit px-4 text-sm font-medium`}>
          <RefreshIcon size={16} />
          Retry
        </button>
      )}
    </div>
  );
}

/** Screen title: icon, small-caps title (as before the refresh), and one line saying what the screen is for. */
export function PageTitle({ icon, children, sub }: { icon: ReactNode; children: ReactNode; sub?: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-3">
        <span className="text-accent">{icon}</span>
        <h1 className="text-label uppercase text-ink">{children}</h1>
      </div>
      {sub && <p className="max-w-3xl text-sm text-muted">{sub}</p>}
    </div>
  );
}
