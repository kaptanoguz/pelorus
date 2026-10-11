import { create } from "zustand";

/**
 * A bridge form that another screen asks the Tasks screen to open (the manual entry form points at the form its
 * log line cites). The Tasks screen opens it and clears the request.
 */
interface FormRequestState {
  templateId: string | null;
  request: (templateId: string) => void;
  clear: () => void;
}

export const useFormRequest = create<FormRequestState>((set) => ({
  templateId: null,
  request: (templateId) => set({ templateId }),
  clear: () => set({ templateId: null }),
}));
