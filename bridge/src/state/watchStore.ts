import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

/**
 * The officer on watch at this station, picked from the crew list. Approve
 * and dismiss are recorded under this officer; the PIN dialog offers them as
 * the signer. Kept per station in localStorage.
 */
interface WatchState {
  officerId: string | null;
  setOfficerId: (id: string | null) => void;
}

export const useWatchStore = create<WatchState>()(
  persist((set) => ({ officerId: null, setOfficerId: (officerId) => set({ officerId }) }), {
    name: "pelorus.watch-officer",
    storage: createJSONStorage(() => localStorage),
  }),
);
