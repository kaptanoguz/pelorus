import type { ReactNode } from "react";

/** White card on the grey canvas (day); anthracite on black (night). */
export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-xl border border-line bg-surface shadow-card ${className}`}>{children}</div>;
}

export function CardHeader({ icon, title, count }: { icon: ReactNode; title: string; count?: number }) {
  return (
    <div className="flex items-center gap-3 px-5 pb-3 pt-5">
      <span className="text-accent">{icon}</span>
      <h2 className="text-sm font-semibold uppercase tracking-[0.06em] text-ink">{title}</h2>
      {count !== undefined && (
        <span className="min-w-[1.75rem] rounded-md bg-raised px-2 py-0.5 text-center font-mono text-sm font-medium text-ink">
          {count}
        </span>
      )}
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
export function ModalFrame({ labelledBy, children, wide = false, large = false }: { labelledBy: string; children: ReactNode; wide?: boolean; large?: boolean }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/60 p-4 backdrop-blur-md">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        className={`flex max-h-full w-full ${large ? "max-w-3xl" : wide ? "max-w-lg" : "max-w-md"} flex-col gap-5 overflow-y-auto rounded-2xl border border-line bg-surface p-6 shadow-card`}
      >
        {children}
      </div>
    </div>
  );
}

export const buttonBase = "min-h-touch rounded-xl px-6 text-base font-semibold disabled:cursor-not-allowed disabled:opacity-40";
export const buttonPrimary = `${buttonBase} bg-accent text-on-accent day:shadow-raised night:bg-transparent night:text-accent night:shadow-[inset_0_0_0_1.5px_currentColor]`;
export const buttonSecondary = `${buttonBase} border border-line bg-raised text-ink`;
