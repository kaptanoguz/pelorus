import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { httpFleetApi } from "./api/fleet";
import { createSampleFleetApi } from "./api/sample";
import { FleetDashboard } from "./components/FleetDashboard";

const API_URL = import.meta.env.VITE_OFFICE_API_URL ?? "http://localhost:8090";
const TOKEN_KEY = "pelorus.office.token";
const SAMPLE_KEY = "pelorus.office.sample";
// The deployed build uses "/" (same origin as the page): "/" + "/v1/..." would be a protocol-relative URL.
const ROOT = API_URL.replace(/\/+$/, "");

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

type Login = { error: string | null; busy: boolean };

// With PELORUS_OFFICE_PIN set on the office server, the dashboard asks for that PIN and gets a session token
// for 12 hours; the long office token stays as a fallback ("Use the office token instead").
function SignIn({ onToken, onSample }: { onToken: (t: string) => void; onSample: () => void }) {
  const [value, setValue] = useState("");
  const [pinLogin, setPinLogin] = useState(false);
  const [useToken, setUseToken] = useState(false);
  const [state, setState] = useState<Login>({ error: null, busy: false });

  useEffect(() => {
    let live = true;
    fetch(`${ROOT}/v1/office/auth`)
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => live && setPinLogin(j?.pin_login === true))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  const byPin = pinLogin && !useToken;

  async function submit() {
    const v = value.trim();
    if (!v) return;
    if (!byPin) return onToken(v);
    setState({ error: null, busy: true });
    try {
      const r = await fetch(`${ROOT}/v1/office/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin: v }),
      });
      const body = await r.json().catch(() => ({}));
      if (r.ok) return onToken(body.token);
      const d = body.detail ?? {};
      if (r.status === 423 && d.locked_until) {
        const t = new Date(d.locked_until).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
        setState({ error: `Too many wrong PINs. Try again after ${t}.`, busy: false });
      } else if (r.status === 401) {
        setState({ error: `Wrong PIN. ${d.attempts_left ?? ""} tries left.`.replace("  ", " "), busy: false });
      } else {
        setState({ error: "Could not sign in. Check the office server.", busy: false });
      }
    } catch {
      setState({ error: "Office server not reachable.", busy: false });
    }
    setValue("");
  }

  return (
    <div className="flex h-screen items-center justify-center bg-canvas">
      <form
        className="w-[26rem] max-w-[calc(100vw-2rem)] rounded-2xl border border-line bg-surface p-8 shadow-card"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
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
          {byPin ? "Office PIN" : "Office access token"}
        </label>
        <input
          id="token"
          name={byPin ? "pin" : "token"}
          type="password"
          inputMode={byPin ? "numeric" : undefined}
          autoComplete="off"
          autoFocus={byPin}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className="mt-1.5 h-11 w-full rounded-xl border border-line px-3 text-sm focus:border-accent focus:outline-none"
        />
        {state.error && (
          <p role="alert" className="mt-2 text-xs font-medium text-red-700">
            {state.error}
          </p>
        )}
        <p className="mt-2 text-xs text-muted">
          Read-only fleet view. Server: <span className="font-mono">{API_URL}</span>
        </p>
        <button
          type="submit"
          disabled={state.busy}
          className="mt-6 h-11 w-full rounded-xl bg-accent text-sm font-medium text-surface shadow-card transition-colors hover:bg-accent-strong disabled:opacity-60"
        >
          Open fleet log
        </button>
        {pinLogin && (
          <button
            type="button"
            onClick={() => {
              setUseToken(!useToken);
              setValue("");
              setState({ error: null, busy: false });
            }}
            className="mt-3 w-full text-xs text-muted underline"
          >
            {useToken ? "Use the PIN instead" : "Use the office token instead"}
          </button>
        )}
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
