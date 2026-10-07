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

Nothing here writes to a ship record. A countersignature that no longer
matches its page shows as NOT VALID, never as countersigned.

© 2026 Pelorus. All rights reserved.
