/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Office server base URL, e.g. https://office.example.com. Default: http://localhost:8090. */
  readonly VITE_OFFICE_API_URL?: string;
}
