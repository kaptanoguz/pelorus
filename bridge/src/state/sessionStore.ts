import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

/**
 * Who is signed in on this station: the session token the ship server gave for a crew member's PIN
 * (core auth/session.py). Kept in sessionStorage, so a reload keeps it and closing the browser signs out;
 * the server also ends it after its idle time. Every request carries the token (../api/http.ts).
 */
interface SessionState {
  token: string | null;
  userId: string | null;
  /** The PIN is the office's temporary one: the member chooses their own before anything else. */
  pinChangeRequired: boolean;
  signIn: (token: string, userId: string, pinChangeRequired: boolean) => void;
  pinChanged: () => void;
  signOut: () => void;
}

export const useSessionStore = create<SessionState>()(
  persist(
    (set) => ({
      token: null,
      userId: null,
      pinChangeRequired: false,
      signIn: (token, userId, pinChangeRequired) => set({ token, userId, pinChangeRequired }),
      pinChanged: () => set({ pinChangeRequired: false }),
      signOut: () => set({ token: null, userId: null, pinChangeRequired: false }),
    }),
    { name: "pelorus.session", storage: createJSONStorage(() => sessionStorage) },
  ),
);
