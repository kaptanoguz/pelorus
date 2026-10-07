import { useMemo, useState } from "react";
import { httpFleetApi } from "./api/fleet";
import { FleetDashboard } from "./components/FleetDashboard";

const API_URL = import.meta.env.VITE_OFFICE_API_URL ?? "http://localhost:8090";
const TOKEN_KEY = "pelorus.office.token";

function readToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

// The office token is typed in once per browser tab and kept in session
// storage only: never built into the bundle, gone when the tab closes.
export function App() {
  const [token, setToken] = useState<string | null>(readToken);
  const api = useMemo(() => (token ? httpFleetApi(API_URL, token) : null), [token]);

  if (!api) return <SignIn onToken={(t) => { sessionStorage.setItem(TOKEN_KEY, t); setToken(t); }} />;
  return (
    <FleetDashboard
      api={api}
      onSignOut={() => {
        sessionStorage.removeItem(TOKEN_KEY);
        setToken(null);
      }}
    />
  );
}

function SignIn({ onToken }: { onToken: (t: string) => void }) {
  const [value, setValue] = useState("");
  return (
    <div className="flex h-screen items-center justify-center">
      <form
        className="w-96 rounded-lg border border-line bg-surface p-6"
        onSubmit={(e) => {
          e.preventDefault();
          if (value.trim()) onToken(value.trim());
        }}
      >
        <p className="text-sm font-semibold tracking-[0.18em]">PELORUS · OFFICE</p>
        <label className="mt-5 block text-xs uppercase tracking-wider text-muted" htmlFor="token">
          Office access token
        </label>
        <input
          id="token"
          type="password"
          autoComplete="off"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className="mt-1 h-9 w-full rounded-md border border-line px-2.5 text-sm focus:border-accent focus:outline-none"
        />
        <p className="mt-2 text-xs text-muted">Read-only fleet view. Server: <span className="font-mono">{API_URL}</span></p>
        <button type="submit" className="mt-5 h-9 w-full rounded-md bg-ink text-sm font-medium text-surface">
          Open fleet log
        </button>
      </form>
    </div>
  );
}
