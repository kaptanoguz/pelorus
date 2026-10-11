import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { httpFleetApi } from "./api/fleet";
import { createSampleFleetApi } from "./api/sample";
import { FleetDashboard } from "./components/FleetDashboard";

const API_URL = import.meta.env.VITE_OFFICE_API_URL ?? "http://localhost:8090";
const TOKEN_KEY = "pelorus.office.token";
const SAMPLE_KEY = "pelorus.office.sample";

function read(key: string): string | null {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null) {
  try {
    if (value === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, value);
  } catch {
    /* session storage unavailable: the choice lasts until reload */
  }
}

// The office token is typed in once per browser tab and kept in session
// storage only: never built into the bundle, gone when the tab closes. Sample
// data (an invented fleet, labelled on every screen) needs no token and never
// touches the office server.
export function App() {
  const [token, setToken] = useState<string | null>(() => read(TOKEN_KEY));
  const [sample, setSample] = useState<boolean>(() => read(SAMPLE_KEY) === "1");
  const queryClient = useQueryClient();
  const live = useMemo(() => (token ? httpFleetApi(API_URL, token) : null), [token]);
  const demo = useMemo(() => createSampleFleetApi(), []);

  const setSampleMode = (on: boolean) => {
    write(SAMPLE_KEY, on ? "1" : null);
    // The sample fleet and the office server share query keys; without this the
    // other source's ship list stays in the cache and its IMOs get sent to the wrong API.
    queryClient.clear();
    setSample(on);
  };

  const api = sample ? demo : live;
  if (!api) {
    return (
      <SignIn
        onToken={(t) => {
          write(TOKEN_KEY, t);
          setToken(t);
        }}
        onSample={() => setSampleMode(true)}
      />
    );
  }
  return (
    <FleetDashboard
      key={sample ? "sample" : "live"}
      api={api}
      sample={sample}
      onSample={live || sample ? setSampleMode : undefined}
      onSignOut={() => {
        write(TOKEN_KEY, null);
        write(SAMPLE_KEY, null);
        queryClient.clear();
        setToken(null);
        setSample(false);
      }}
    />
  );
}

function SignIn({ onToken, onSample }: { onToken: (t: string) => void; onSample: () => void }) {
  const [value, setValue] = useState("");
  return (
    <div className="flex h-screen items-center justify-center bg-canvas">
      <form
        className="w-[26rem] rounded-2xl border border-line bg-surface p-8 shadow-card"
        onSubmit={(e) => {
          e.preventDefault();
          if (value.trim()) onToken(value.trim());
        }}
      >
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent text-surface" aria-hidden>
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="8.5" />
              <path d="m15.5 8.5-2 5-5 2 2-5 5-2Z" />
            </svg>
          </span>
          <p className="text-lg font-semibold tracking-tight">Pelorus Shore</p>
        </div>
        <label className="mt-7 block text-sm font-medium text-ink" htmlFor="token">
          Office access token
        </label>
        <input
          id="token"
          type="password"
          autoComplete="off"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className="mt-1.5 h-11 w-full rounded-xl border border-line px-3 text-sm focus:border-accent focus:outline-none"
        />
        <p className="mt-2 text-xs text-muted">
          Read-only fleet view. Server: <span className="font-mono">{API_URL}</span>
        </p>
        <button type="submit" className="mt-6 h-11 w-full rounded-xl bg-accent text-sm font-medium text-surface shadow-card transition-colors hover:bg-accent-strong">
          Open fleet log
        </button>
        <button
          type="button"
          onClick={onSample}
          className="mt-3 h-11 w-full rounded-xl border border-line text-sm font-medium text-ink transition-colors hover:bg-raised"
        >
          Preview with sample data
        </button>
      </form>
    </div>
  );
}
