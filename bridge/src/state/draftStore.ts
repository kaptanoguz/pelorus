import { create } from "zustand";
import type { FormBook } from "../api/types";

/** A draft the officer asked to start (from a to-do or a template); the Live logs column shows its form. */
export interface DraftRequest {
  book: FormBook;
  entryCode: string;
  /** Field values filled in when the form opens, by field name. */
  defaults?: Record<string, string>;
  /** What the officer tapped, for the form's heading. */
  label: string;
  /** A new number per request, so asking for the same form twice starts it afresh. */
  nonce: number;
}

interface DraftState {
  request: DraftRequest | null;
  /** The last draft opened, said once in the Live logs column. */
  opened: string | null;
  open: (req: Omit<DraftRequest, "nonce">) => void;
  close: () => void;
  setOpened: (text: string | null) => void;
}

let nonce = 0;

export const useDraftStore = create<DraftState>((set) => ({
  request: null,
  opened: null,
  open: (req) => set({ request: { ...req, nonce: ++nonce }, opened: null }),
  close: () => set({ request: null }),
  setOpened: (opened) => set({ opened, request: null }),
}));
