export type NeonTone = "accent" | "ok" | "caution" | "alarm";

const FILL: Record<NeonTone, string> = {
  accent: "bg-accent shadow-[0_0_12px_rgb(var(--c-accent)/0.65)]",
  ok: "bg-ok shadow-[0_0_12px_rgb(var(--c-ok)/0.6)]",
  caution: "bg-caution shadow-[0_0_12px_rgb(var(--c-caution)/0.6)]",
  alarm: "bg-alarm shadow-[0_0_12px_rgb(var(--c-alarm)/0.65)]",
};

/** A hairline progress bar with a soft glow in the tone's colour. The number belongs next to it, in large type. */
export function NeonBar({ percent, label, tone = "accent" }: { percent: number; label: string; tone?: NeonTone }) {
  const p = Math.max(0, Math.min(100, percent));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(p)}
      className="h-[3px] w-full rounded-full bg-line/70"
    >
      <div className={`h-full rounded-full transition-[width] duration-700 ease-out motion-reduce:transition-none ${FILL[tone]}`} style={{ width: `${p}%` }} />
    </div>
  );
}

/** Soft colour behind glass: two blurred accent glows. Put it first inside a `relative isolate overflow-hidden` box. */
export function GlassHalo() {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10">
      <div className="absolute -left-16 -top-20 h-56 w-56 rounded-full bg-accent/25 blur-3xl" />
      <div className="absolute -bottom-24 right-0 h-56 w-72 rounded-full bg-info/15 blur-3xl" />
    </div>
  );
}
