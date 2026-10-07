export function Empty({ children, tone }: { children: React.ReactNode; tone?: "alarm" }) {
  return (
    <div
      className={`flex flex-1 items-center justify-center rounded-lg border border-dashed border-line bg-surface text-sm ${tone === "alarm" ? "text-alarm" : "text-muted"}`}
    >
      {children}
    </div>
  );
}

export function Stat({ label, value, tone }: { label: string; value: number; tone?: "ok" | "caution" | "alarm" }) {
  const color = tone === "ok" ? "text-ok" : tone === "caution" ? "text-caution" : tone === "alarm" ? "text-alarm" : "text-ink";
  return (
    <div className="rounded-lg border border-line bg-surface px-4 py-3">
      <p className="text-[11px] uppercase tracking-wider text-muted">{label}</p>
      <p className={`mt-1 font-mono text-2xl ${color}`}>{value}</p>
    </div>
  );
}
