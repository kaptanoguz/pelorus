# Pelorus Bridge

The bridge screen of the Pelorus deck log: a PWA for the bridge PC or a
tablet. First stage: the layout, the status bar and the day / twilight /
night display modes.

```
npm install
npm run dev        # http://localhost:5173
npm test
npm run build      # typecheck + production build with service worker
```

**The app runs on demo data.** core/ has no ship-side HTTP API for the UI
yet, so `src/api/mock.ts` stands in for it. Nothing on screen comes from a
sensor, the event store or the office. Degraded states can be tried from the
address bar: `?mock=server-down`, `no-feed`, `no-fix`, `sync-offline`,
`sync-halted` (comma-separated).

## Approve and sign

Approving a pending entry is one tap (core `LogApproved`; the entry joins the
log but is not locked). **Sign** always opens `PinSignatureModal`: the
signer's 4–6 digit PIN, entered on the keyboard or the on-screen keypad, is
sent with the sign request so the ship server can check it against the
signer's role (RBAC). A signed revision is locked. Sign stays disabled until
the entry is approved.

On the demo layer the PIN is compared in the browser with a fixed demo PIN
(`1234`), no role check is real and nothing is written. The dialog says so.

## Layout

```
┌ TopStatusBar: vessel · UTC · ship time (ZD) · position · SOG · HDG · ship server · office sync · mode ┐
├ Watch tasks ─────────┬ Pending entries ──────────────────┬ Quick events ───┤
│ checklists for this  │ drafts from checklists, sensors   │ context buttons │
│ watch                │ and quick events, waiting for the │ (open a draft)  │
│                      │ officer to approve and sign       │                 │
└──────────────────────┴───────────────────────────────────┴─────────────────┘
```

Three columns from 1024 px wide, stacked below. Each region scrolls and fails
on its own (`ErrorBoundary`), so a broken panel never blanks the screen.

## Display modes

| Mode | For | Palette |
|---|---|---|
| Day | bright bridge | dark ink on light grey, high contrast |
| Twilight | dusk, dawn | dim amber and red on near black, no blue |
| Night | dark bridge | `#000000` background, dim pure red text, dim green only for "ok"; no white or blue anywhere |

- Palettes live in `src/theme/tokens.js`, the single source for
  `tailwind.config.js` and for the tests that enforce the night rules.
- Components only use semantic colours (`bg-canvas`, `text-ink`,
  `border-line`, `text-alarm` ...). Tailwind's default colours are removed,
  so `text-white` or `bg-blue-500` produce no CSS at all.
- `day:`, `twilight:` and `night:` variants exist for the few places that
  differ by mode (e.g. the selected mode is outlined at night, not filled).
- The mode is kept in a Zustand store (`src/state/themeStore.ts`), persisted
  to `localStorage`. An inline script in `index.html` applies it before the
  first paint, and the page is black until then: a reload at night never
  flashes white. Default is night.

Touch targets: `min-h-touch` (56 px) and `min-h-touch-lg` (64 px), against
~40 px for a typical web button.

## Offline behaviour

- The service worker (vite-plugin-pwa) precaches the app shell and fonts;
  the screen opens with the ship server down. Fonts are bundled, nothing is
  loaded from the internet.
- Ship server data goes through React Query. Its cache is persisted to
  `localStorage`, so after a failed refetch or a reload the panels keep the
  last data and say how old it is.
- Queries ignore `navigator.onLine`: the ship server is on the LAN and is
  reachable when the ship has no internet.
- Navigation in the status bar is never shown from cache. If the ship server
  is silent for more than 10 s, or the snapshot says `no_feed`, `no_fix` or
  `invalid_checksum`, position, SOG and HDG are blanked and the reason is
  shown, as the NMEA snapshot itself never carries the last good value.

## Types

`src/api/types.ts` mirrors `core/pelorus_core` (models, projection,
checklist) and `core/schemas` with the same field names. `src/api/client.ts`
is the interface a FastAPI ship server will implement.
