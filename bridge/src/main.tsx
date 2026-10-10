import "@fontsource/ibm-plex-sans/300.css";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./index.css";

import { PersistQueryClientProvider } from "@tanstack/react-query-persist-client";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { registerSW } from "virtual:pwa-register";
import { CACHE_BUSTER, CACHE_MAX_AGE_MS, makePersister, makeQueryClient } from "./api/queries";
import { App } from "./App";
import { bindThemeToDocument } from "./state/themeStore";

bindThemeToDocument();
registerSW({ immediate: true });

const queryClient = makeQueryClient();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <PersistQueryClientProvider
      client={queryClient}
      persistOptions={{ persister: makePersister(), maxAge: CACHE_MAX_AGE_MS, buster: CACHE_BUSTER }}
    >
      <App />
    </PersistQueryClientProvider>
  </StrictMode>,
);
