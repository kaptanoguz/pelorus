export type BarTone = "primary" | "accent" | "ok" | "caution" | "alarm";

const FILL: Record<BarTone, string> = {
  primary: "bg-primary",
  accent: "bg-accent",
  ok: "bg-ok",
  caution: "bg-caution",
  alarm: "bg-alarm",
};

/** A thick, flat progress bar: square ends, solid fill on a solid track, no glow. The number belongs next to it, in large type. */
export function FlatBar({ percent, label, tone = "accent" }: { percent: number; label: string; tone?: BarTone }) {
  const p = Math.max(0, Math.min(100, percent));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(p)}
      className="h-4 w-full rounded-sm border border-line-strong bg-field"
    >
      {/* Moves in four hard steps, not a slide. */}
      <div className={`h-full transition-[width] duration-200 [transition-timing-function:steps(4,end)] motion-reduce:transition-none ${FILL[tone]}`} style={{ width: `${p}%` }} />
    </div>
  );
}
