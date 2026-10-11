import type { ReactNode } from "react";
import { AlertIcon, CheckIcon, HelpIcon, OffIcon, RefreshIcon } from "./icons";

/** White card on the grey canvas (day); anthracite on black (night). */
export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-2xl border border-line bg-surface shadow-card ${className}`}>{children}</div>;
}

export function CardHeader({ icon, title, count, action }: { icon: ReactNode; title: string; count?: number; action?: ReactNode }) {
  return (
    <div className="flex items-center gap-3 px-5 pb-3 pt-5">
      <span className="text-accent">{icon}</span>
      <h2 className="text-sm font-semibold uppercase tracking-[0.06em] text-ink">{title}</h2>
      {count !== undefined && (
        <span className="min-w-[1.75rem] rounded-md bg-raised px-2 py-0.5 text-center font-mono text-sm font-medium text-ink">
          {count}
        </span>
      )}
      {action && <span className="ml-auto">{action}</span>}
    </div>
  );
}

export type Tone = "info" | "ok" | "caution" | "alarm" | "accent";

const TONE: Record<Tone, string> = {
  info: "bg-info/10 text-info",
  ok: "bg-ok/10 text-ok",
  caution: "bg-caution/15 text-caution",
  alarm: "bg-alarm/10 text-alarm",
  accent: "bg-accent/15 text-accent",
};

export function Tag({ children, tone = "info" }: { children: ReactNode; tone?: Tone }) {
  return (
    <span className={`inline-flex items-center rounded-md px-2 py-1 text-xs font-medium uppercase tracking-wide ${TONE[tone]}`}>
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
        className="stroke-accent"
      />
      <text x="32" y="37" textAnchor="middle" className="fill-ink font-mono text-[14px] font-semibold">
        {Math.round(p)}%
      </text>
    </svg>
  );
}

/** Centered dialog over a blurred, dimmed dashboard. */
export function ModalFrame({ labelledBy, children, wide = false, large = false, xl = false }: { labelledBy: string; children: ReactNode; wide?: boolean; large?: boolean; xl?: boolean }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/60 p-4 backdrop-blur-md">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        className={`flex max-h-full w-full ${xl ? "max-w-5xl" : large ? "max-w-3xl" : wide ? "max-w-lg" : "max-w-md"} flex-col gap-5 overflow-y-auto rounded-2xl border border-line bg-surface p-6 shadow-card`}
      >
        {children}
      </div>
    </div>
  );
}

export const buttonBase = "min-h-touch rounded-xl px-6 text-base font-semibold disabled:cursor-not-allowed disabled:opacity-40";
export const buttonPrimary = `${buttonBase} bg-accent text-on-accent day:shadow-raised night:bg-transparent night:text-accent night:shadow-[inset_0_0_0_1.5px_currentColor]`;
export const buttonSecondary = `${buttonBase} border border-line bg-raised text-ink`;

// --- Status vocabulary ---------------------------------------------------------
// Every state is icon + colour + word, never colour alone.

export type Health = "ok" | "caution" | "alarm" | "unknown" | "syncing";

const HEALTH_TEXT: Record<Health, string> = { ok: "text-ok", caution: "text-caution", alarm: "text-alarm", unknown: "text-muted", syncing: "text-info" };
const HEALTH_BG: Record<Health, string> = { ok: "bg-ok", caution: "bg-caution", alarm: "bg-alarm", unknown: "bg-muted", syncing: "bg-info" };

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
    <span className={`inline-flex items-center gap-1.5 font-mono text-xs font-semibold uppercase tracking-wide ${HEALTH_TEXT[health]}`}>
      {HEALTH_ICON[health]}
      {children}
    </span>
  );
}

/** Label above a value; the value is the largest thing in the block. */
export function Metric({ label, children, unit, sub, className = "" }: { label: string; children: ReactNode; unit?: string; sub?: ReactNode; className?: string }) {
  return (
    <div className={`flex min-w-0 flex-col gap-1 ${className}`}>
      <span className="text-xs font-medium uppercase tracking-[0.06em] text-muted">{label}</span>
      <span className="font-mono text-2xl font-medium tabular-nums text-ink">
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
    <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(p)} className="h-2 w-full overflow-hidden rounded-full bg-raised">
      <div className={`h-full rounded-full transition-[width] duration-300 ${fill}`} style={{ width: `${p}%` }} />
    </div>
  );
}

/** Two to four mutually exclusive choices, large enough for gloves. */
export function SegmentedControl<T extends string>({ label, options, value, onChange }: { label: string; options: { value: T; label: string }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex gap-1 rounded-xl border border-line bg-raised p-1">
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
  return <div aria-hidden="true" className={`animate-pulse rounded-lg bg-raised ${className}`} />;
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
    <div role={kind === "error" || kind === "offline" ? "status" : undefined} className={`flex flex-col gap-2 rounded-xl border border-dashed border-line px-4 py-4 ${className}`}>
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
        <button type="button" onClick={onRetry} className="inline-flex min-h-[2.75rem] w-fit items-center gap-2 rounded-lg border border-line bg-raised px-4 text-sm font-medium text-ink">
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
        <h1 className="text-sm font-semibold uppercase tracking-[0.06em] text-ink">{children}</h1>
      </div>
      {sub && <p className="max-w-3xl text-sm text-muted">{sub}</p>}
    </div>
  );
}
