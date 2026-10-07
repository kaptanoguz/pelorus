/// <reference types="vite/client" />

declare const __APP_VERSION__: string;

interface ImportMetaEnv {
  /** Ship server base URL, e.g. http://bridge-pc.local:8080. Unset: demo data, signing refused. */
  readonly VITE_SHIP_API_URL?: string;
}
