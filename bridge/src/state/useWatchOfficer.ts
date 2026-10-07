import { useCrew } from "../api/queries";
import type { Officer } from "../api/types";
import { useWatchStore } from "./watchStore";

/** The officer on watch at this station, if they are still an active crew member. */
export function useWatchOfficer(): Officer | null {
  const id = useWatchStore((s) => s.officerId);
  const member = useCrew().data?.find((m) => m.user_id === id && m.active);
  return member ? { officer_id: member.user_id, name: member.name, rank: member.rank } : null;
}
