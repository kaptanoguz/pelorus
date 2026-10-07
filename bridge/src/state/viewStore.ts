import { create } from "zustand";

export type View = "home" | "orders" | "tanks";

/** Which screen the bridge station shows. Not persisted: a reload opens Home. */
interface ViewState {
  view: View;
  setView: (view: View) => void;
}

export const useViewStore = create<ViewState>((set) => ({ view: "home", setView: (view) => set({ view }) }));
