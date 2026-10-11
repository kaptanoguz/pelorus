import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { AssignableRank, CrewAssignResult, CrewAssignment, FleetApi, SigningRole } from "../api/fleet";
import { rankLabel, shipDateTime } from "../lib/format";

// Crew accounts: the office makes the account and a temporary PIN; the ship picks it up at its next sync and the
// person chooses their own PIN at first use. The PIN is shown once, here. The mail to the ship names the person and
// never carries the PIN.

const RANKS: AssignableRank[] = [
  "chief_officer",
  "second_officer",
  "third_officer",
  "chief_engineer",
  "second_engineer",
  "third_engineer",
  "fourth_engineer",
  "electro_technical_officer",
  "cadet",
  "rating",
];

/** The signing role a rank can hold (core/pelorus_core/auth/roles.py); none for cadets, ETOs and ratings. */
export function signingRoleFor(rank: AssignableRank): SigningRole | null {
  if (rank === "chief_officer" || rank === "second_officer" || rank === "third_officer") return "oow";
  if (rank === "chief_engineer") return "chief_engineer";
  if (rank === "second_engineer" || rank === "third_engineer" || rank === "fourth_engineer") return "duty_engineer";
  return null;
}

const ROLE_LABEL: Record<SigningRole, string> = {
  oow: "Officer of the watch",
  chief_engineer: "Chief engineer",
  duty_engineer: "Duty engineer",
};

const MAIL_LABEL: Record<CrewAssignment["mail"], string> = {
  sent: "Mail sent to the ship",
  failed: "Mail failed",
  not_configured: "No mail (SMTP not set up)",
  no_address: "No mail (no ship address)",
};

const inputCls =
  "h-9 rounded-md border border-line bg-surface px-2.5 text-sm text-ink focus:border-accent focus:outline-none";

export function CrewView({ api, vesselId, vesselName }: { api: FleetApi; vesselId: string; vesselName: string }) {
  const qc = useQueryClient();
  const crew = useQuery({ queryKey: ["fleet", "crew", vesselId], queryFn: () => api.getCrew(vesselId), refetchInterval: 30_000 });
  const [userId, setUserId] = useState("");
  const [name, setName] = useState("");
  const [rank, setRank] = useState<AssignableRank>("third_officer");
  const [canSign, setCanSign] = useState(true);
  const [issued, setIssued] = useState<{ result: CrewAssignResult; vesselName: string } | null>(null);
  const role = signingRoleFor(rank);

  const assign = useMutation({
    mutationFn: () =>
      api.assignCrew(vesselId, { user_id: userId.trim(), name: name.trim(), rank, roles: canSign && role ? [role] : [] }),
    onSuccess: (result) => {
      setIssued({ result, vesselName });
      setUserId("");
      setName("");
      void qc.invalidateQueries({ queryKey: ["fleet", "crew", vesselId] });
    },
  });

  const valid = /^[A-Za-z0-9._-]+$/.test(userId.trim()) && name.trim().length > 0;

  return (
    <div className="min-h-0 flex-1 overflow-auto">
      {issued && (
        <div role="status" className="mb-5 rounded-2xl border border-caution bg-surface px-5 py-4">
          <p className="text-sm font-medium">
            Temporary PIN for {issued.result.assignment.name} ({issued.result.assignment.user_id}) on {issued.vesselName}
          </p>
          <p className="mt-2 font-mono text-3xl tracking-[0.3em]" aria-label="Temporary PIN">
            {issued.result.temporary_pin}
          </p>
          <p className="mt-2 text-sm text-muted">
            Shown once. Give it to the person yourself (phone or in person): it is not in the mail to the ship and the
            office does not keep it. It cannot sign anything; the person must choose their own PIN at first use
            (Account &gt; Change PIN). {MAIL_LABEL[issued.result.assignment.mail]}.
          </p>
          <button type="button" onClick={() => setIssued(null)} className="mt-3 text-sm text-accent underline">
            I have noted it, hide
          </button>
        </div>
      )}

      <form
        className="mb-6 flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid && !assign.isPending) assign.mutate();
        }}
      >
        <label className="flex flex-col gap-1">
          <span className="text-[11px] font-medium uppercase tracking-wider text-muted">User ID</span>
          <input id="crew-user-id" name="user_id" className={inputCls + " w-36"} placeholder="3O-DEMIR" value={userId} onChange={(e) => setUserId(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-[11px] font-medium uppercase tracking-wider text-muted">Name (printed with the signature)</span>
          <input id="crew-name" name="name" className={inputCls + " w-60"} placeholder="A. Demir" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-[11px] font-medium uppercase tracking-wider text-muted">Rank</span>
          <select id="crew-rank" name="rank" className={inputCls + " w-52"} value={rank} onChange={(e) => setRank(e.target.value as AssignableRank)}>
            {RANKS.map((r) => (
              <option key={r} value={r}>
                {rankLabel(r)}
              </option>
            ))}
          </select>
        </label>
        {role && (
          <label className="flex h-9 cursor-pointer select-none items-center gap-2 rounded-md border border-line bg-raised px-3 text-sm">
            <input type="checkbox" className="accent-accent" checked={canSign} onChange={(e) => setCanSign(e.target.checked)} />
            May sign as {ROLE_LABEL[role]}
          </label>
        )}
        <button
          type="submit"
          disabled={!valid || assign.isPending}
          className="h-9 rounded-md bg-accent px-4 text-sm font-medium text-white disabled:opacity-50"
        >
          {assign.isPending ? "Assigning…" : "Assign to " + vesselName}
        </button>
        {assign.error && <p className="w-full text-sm text-alarm">{assign.error.message}</p>}
      </form>
      <p className="-mt-3 mb-5 text-xs text-muted">
        Using an existing user ID issues a new temporary PIN for that person. The master is enrolled on board and cannot
        be assigned here.
      </p>

      {crew.isPending ? (
        <p className="text-sm text-muted">Loading…</p>
      ) : crew.error ? (
        <p className="text-sm text-alarm">{crew.error.message}</p>
      ) : crew.data.length === 0 ? (
        <p className="text-sm text-muted">No accounts assigned from the office for this ship yet.</p>
      ) : (
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-line text-left text-[11px] uppercase tracking-wider text-muted">
              <th className="py-2 pr-4 font-medium">Person</th>
              <th className="py-2 pr-4 font-medium">Rank</th>
              <th className="py-2 pr-4 font-medium">Signs as</th>
              <th className="py-2 pr-4 font-medium">Assigned</th>
              <th className="py-2 pr-4 font-medium">On board</th>
              <th className="py-2 font-medium">Mail</th>
            </tr>
          </thead>
          <tbody>
            {crew.data.map((a) => (
              <tr key={a.assignment_id} className="border-b border-line align-top">
                <td className="py-2 pr-4">
                  {a.name} <span className="font-mono text-xs text-muted">{a.user_id}</span>
                </td>
                <td className="py-2 pr-4">{rankLabel(a.rank)}</td>
                <td className="py-2 pr-4">{a.roles.length ? a.roles.map((r) => ROLE_LABEL[r as SigningRole] ?? r).join(", ") : "—"}</td>
                <td className="py-2 pr-4 font-mono text-xs">{shipDateTime(a.created_at, 0)} UTC</td>
                <td className={`py-2 pr-4 ${a.status === "applied" ? "text-ok" : "text-caution"}`}>
                  {a.status === "applied" ? `Applied ${shipDateTime(a.applied_at ?? a.created_at, 0)} UTC` : "Waiting for the ship's next sync"}
                </td>
                <td className={`py-2 ${a.mail === "failed" ? "text-alarm" : "text-muted"}`} title={a.mail_error ?? undefined}>
                  {MAIL_LABEL[a.mail]}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
