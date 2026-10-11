export function Empty({ children, tone }: { children: React.ReactNode; tone?: "alarm" }) {
  return (
    <div
      className={`flex flex-1 items-center justify-center rounded-2xl border border-dashed border-line bg-surface p-10 text-sm ${tone === "alarm" ? "text-alarm" : "text-muted"}`}
    >
      {children}
    </div>
  );
}

export function Stat({ label, value, tone }: { label: string; value: number; tone?: "ok" | "caution" | "alarm" }) {
  const color = tone === "ok" ? "text-ok" : tone === "caution" ? "text-caution" : tone === "alarm" ? "text-alarm" : "text-ink";
  return (
    <div className="rounded-2xl border border-line bg-surface px-5 py-4 shadow-card">
      <p className="text-xs font-medium text-muted">{label}</p>
      <p className={`num mt-1.5 text-2xl font-semibold ${color}`}>{value}</p>
    </div>
  );
}

export type BadgeTone = "ok" | "caution" | "alarm" | "info" | "accent";

const BADGE: Record<BadgeTone, string> = {
  ok: "bg-ok-soft text-ok",
  caution: "bg-caution-soft text-caution",
  alarm: "bg-alarm-soft text-alarm",
  info: "bg-raised text-info",
  accent: "bg-accent-soft text-accent-strong",
};

/** Pastel status pill: soft background, dark text. */
export function Badge({ tone, children, title }: { tone: BadgeTone; children: React.ReactNode; title?: string }) {
  return (
    <span title={title} className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ${BADGE[tone]}`}>
      <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current opacity-70" />
      {children}
    </span>
  );
}
