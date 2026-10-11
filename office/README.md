# Pelorus Office

The office dashboard: a desktop web app over the office server's read-only
fleet routes (`core/pelorus_core/fleet.py`). First screen: the fleet log,
the vessel list on the left and one vessel's book per day on the right, with
each page's countersignature state.

```
npm install
npm run dev        # http://localhost:5174
npm test
npm run build
```

Set `VITE_OFFICE_API_URL` to the office server (default `http://localhost:8090`,
see `core/README.md`, "Office server and fleet log"). The office token is
typed in once per tab and kept in session storage only. The office server
must list the dashboard's origin in `PELORUS_OFFICE_CORS_ORIGINS`.

## Pelorus Shore layout

The app opens in the Shore layout: a full-height sidebar (the six views, the
fleet list) and a scrolling page, daylight only. Components: `ShoreLayout`,
`ShoreDashboard` (Fleet overview), status pills in `ui.tsx`; metric cells use
`.num` (tabular figures). Colours are the semantic tokens in
`tailwind.config.js` (Azure accent, pastel status pairs).

Sample data: "Preview with sample data" on the sign-in screen, or the
"Sample data" switch in the sidebar, shows an invented fleet (Ada, Efe, Lady
Ela, `src/api/sample.ts`) with a banner on every screen. It needs no token
and never calls the office server.

Nothing here writes to a ship record. A countersignature that no longer
matches its page shows as NOT VALID, never as countersigned.

© 2026 Pelorus. All rights reserved.
