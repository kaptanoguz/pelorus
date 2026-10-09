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

**Ship server.** Set `VITE_SHIP_API_URL` (e.g. `http://localhost:8080`, see
`core/README.md`, "Ship server") and the pending queue, approve, dismiss, sign
the crew list and the quick action buttons come from the ship server. The server must list the UI's
origin in `PELORUS_CORS_ORIGINS`.

```
VITE_SHIP_API_URL=http://localhost:8080 npm run dev
```

A quick action opens a pending deck log draft (`POST /v1/entries`) with the
navigation snapshot of the moment; it needs the officer on watch to be chosen,
one press opens one draft (idempotency key), and with no answer from the
server nothing is queued: the panel says so.

Status, checklists, activity and notes have no ship route yet
and stay on demo data (`src/api/mock.ts`); the banner says so. Without
`VITE_SHIP_API_URL` everything is demo data and signing is refused. Degraded
states can be tried from the address bar: `?mock=server-down`, `no-feed`,
`no-fix`, `sync-offline`, `sync-halted` (comma-separated).

## Sign in

With a ship server the station opens on a sign-in screen: each crew member
picks their name and enters their own PIN (`components/LoginScreen.tsx`,
core `POST /v1/auth/login`). The session token lives in sessionStorage
(`state/sessionStore.ts`) and goes with every request; a `401
login_required` (idle, signed off, server restarted) returns to the screen.
A temporary PIN from the office signs in only to choose one's own. With
nobody enrolled yet, the screen makes the master's account. **Account › Sign
out** ends the session. Demo data opens without sign-in.

## Approve and sign

Pick the **officer on watch** once per station (top of Pending approvals,
from the crew enrolled on board); approve and dismiss are recorded under
them. Approving a pending entry is one tap (core `LogApproved`; the entry joins the
log but is not locked). **Approve & Sign** does that tap, then opens the PIN
dialog; cancelling leaves the entry approved and unsigned. **Dismiss** asks
for a reason and keeps the draft on record as dismissed (core
`LogDismissed`); nothing is deleted. **Sign** always opens `PinSignatureModal`
(`entryId`, `currentRevision`): pick the signing officer (only crew whose role
may sign the book are listed, the officer on watch preselected) and enter the
4–6 digit PIN on the keyboard or the on-screen keypad. The ship server checks
the PIN and the role and writes the signature. A signed revision is locked.
Sign stays disabled until the entry is approved.

The dialog answers the server's refusals in plain words: 401 `invalid_pin`
with the attempts left, 423 `locked` with the time the lock ends (five wrong
PINs, five minutes), 409 `stale_revision` with a reload button, 403 when the
role may not sign the book. A signature is never queued: with the server out
of reach the request fails and the entry stays unsigned. There is no demo PIN;
a PIN is only ever checked by the ship server.

## Layout

```
┌ header: Pelorus · display mode · officer on watch ───────────────────────────┐
├ side nav ┬ vessel │ UTC · ship time · position · SOG · HDG · ETA │ health    ┤
│ (Home    ├ Watch tasks ─┬ Pending approvals ──────────┬ Quick actions ─────┤
│  only)   │ checklists   │ drafts waiting for approve  │ context buttons    │
│          │ for watch    │ and PIN signature           │ (open a draft)     │
│          ├ Recent activity ─────────┬ Operational notes ─────────────────────┤
└──────────┴ © 2026 Pelorus. All rights reserved. ───────────────────────────┘
```

Columns from 1280 px wide, stacked below; the side nav shows from 1024 px.
Each card fails on its own (`ErrorBoundary`), so a broken card never blanks
the screen. System health shows only what the screen can see (ship server,
NMEA feed, GNSS fix, office sync), with no percentage. ETA stays empty until
there is a voyage plan.

## Display modes

| Mode | For | Palette |
|---|---|---|
| Day | bright bridge | approved design: light grey canvas, white cards, navy ink, orange accent, soft shadows |
| Twilight | dusk, dawn | dim amber and red on near black, no blue |
| Night | dark bridge | `#09090B` canvas, `#18181B` cards, amber/salmon `#E58B44` text; no white, no blue light, nothing brighter than the text |

- Palettes live in `src/theme/tokens.js`, the single source for
  `tailwind.config.js` and for the tests that enforce the night rules.
  (Night was pure red on black until 2026-10-07; it is now the amber
  palette above.)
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
