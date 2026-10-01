# JOVADO Docker quick start

## Easiest option on macOS

1. Double-click `JOVADO.command` in the JOVADO project folder, or type `jovado` in Terminal. (`START_JOVADO.command` remains as a compatibility shortcut.)
2. If Docker Desktop is closed, the launcher opens it and waits until it is ready.
3. The launcher starts only JOVADO's PostgreSQL container, then starts the Python API and Next.js app locally, and opens the Chart Intelligence page automatically. This avoids Docker Compose needing file-sharing access to the project folder.
4. Double-click `STOP_JOVADO.command` when you want to stop JOVADO. This preserves the database and saved chart drawings.

The local address stays fixed at <http://localhost:3010>. Keep it open or bookmark it. Frontend and backend source changes are watched inside Docker, so the same page updates automatically during development; a normal browser refresh always loads the latest saved version. You do not need a new port or a different link for each change.

If macOS blocks the launcher the first time, right-click it, choose **Open**, then confirm **Open**.

## Direct links

- Dashboard: <http://localhost:3010>
- RELIANCE Chart Intelligence: <http://localhost:3010/chart-intelligence?symbol=RELIANCE>
- API health check: <http://localhost:8020/health>

## Terminal option

From the JOVADO project folder:

```sh
jovado
```

To stop the app without deleting its data:

```sh
docker compose stop
```

Do not use `docker compose down -v` unless you intentionally want to delete the JOVADO PostgreSQL volume and all locally saved data.

The saved Upstox token remains in `backend/.env` and is used only by the Python backend. It is not copied into the frontend image.
