import { create } from "zustand";
import type { Book } from "../api/types";

export const VIEWS = ["home", "voyage", "logbook", "tasks", "orders", "tanks", "engine", "reports", "manual", "settings"] as const;
export type View = (typeof VIEWS)[number];

/** "#/logbook" -> "logbook"; anything else opens Home. */
export function viewFromHash(hash: string): View {
  const name = hash.replace(/^#\/?/, "");
  return (VIEWS as readonly string[]).includes(name) ? (name as View) : "home";
}

const initialView = (): View => (typeof location === "undefined" ? "home" : viewFromHash(location.hash));

/**
 * Which screen the bridge station shows (kept in the address, so reload and back keep it), and which
 * logbook and ship's day the dashboard table and the countersignature show.
 */
interface ViewState {
  view: View;
  setView: (view: View) => void;
  book: Book;
  setBook: (book: Book) => void;
  /** Days before today (ship's date) of the page shown. */
  daysBack: number;
  setDaysBack: (days: number) => void;
}

export const useViewStore = create<ViewState>((set) => ({
  view: initialView(),
  setView: (view) => {
    if (typeof location !== "undefined" && viewFromHash(location.hash) !== view) location.hash = `/${view}`;
    set({ view });
  },
  book: "deck",
  setBook: (book) => set({ book }),
  daysBack: 0,
  setDaysBack: (daysBack) => set({ daysBack: Math.max(0, daysBack) }),
}));

if (typeof window !== "undefined") {
  window.addEventListener("hashchange", () => useViewStore.setState({ view: viewFromHash(location.hash) }));
}
