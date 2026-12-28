# MASTER OFFICIAL — CRAFTLAND V2

CRAFTLAND V2 adds a premium, mobile-responsive MASTER blue/cyan web control panel while retaining the existing Python runner, protocol implementation, SQLite schema, and terminal CLI.

## Features

- Access-key-only login. Permanent owner key defaults to `CRAFT-MASTER-436` and can be overridden with `OWNER_ACCESS_KEY`.
- Owner-only Access Key Manager: generate labelled keys with custom hour duration and activation limits; expiry begins on first activation. Keys can be revoked, and active sessions are blocked after expiry/revocation.
- Signed sessions, CSRF protection, owner-only administration, and private per-user data views.
- Account import from TXT/JSON, account status, search, and remove controls. Passwords are never shown in the UI.
- Session start/stop through the existing `RunnerManager` and original runner implementation.
- Live session telemetry and logs on the dashboard plus a dedicated auto-refreshing terminal (1.8-second polling), with pause and clear-view controls. Clear View only clears the browser display; server audit logs remain preserved.
- Run history, admin user controls, session-access toggles, and activity audit trail.
- MASTER mascot logo and responsive navy/electric-blue/cyan visual identity.

The terminal interface remains available with `python main.py`. The web dashboard is a separate entry point.

## Run locally / Termux / VPS

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

Create a private `.env` file and set a stable secret before exposing the dashboard:

```env
JNL_WEB_SECRET=replace-with-a-long-random-secret
JNL_WEB_HOST=0.0.0.0
JNL_WEB_PORT=8080
JNL_COOKIE_SECURE=0
```

Start the web dashboard:

```bash
python webapp/dashboard.py
```

Or use `./start_web.sh`. Open `http://SERVER-IP:8080` (Railway uses its assigned `PORT` automatically).

## First login

1. Set a strong `OWNER_ACCESS_KEY` in `.env` before deployment. The default requested owner key is `CRAFT-MASTER-436`.
2. Open the dashboard and enter the owner key. The web app adopts the existing admin row when present, preserving its account pool and run history.
3. From **Admin Center → Access Key Manager**, generate user keys with a duration in hours and an activation limit. The timer begins at first successful activation.
4. Share generated keys privately. A key is stored hashed and shown only once after generation. Revoke a key from the same panel when needed. Admin accounts have access by default.

## Deployment

- Railway: deploy from this repository; the Docker image starts the web dashboard and binds to `$PORT`.
- VPS: install requirements, set `.env`, then run `python webapp/dashboard.py` behind a TLS reverse proxy and a process manager.
- Termux: same Python install steps; run `python webapp/dashboard.py` and browse to the device's local address.

For production, set `JNL_COOKIE_SECURE=1` when HTTPS is correctly configured. Use a persistent volume for `webapp/instance` or set `JNL_DATA_DIR` to a persistent directory. Back up the SQLite database and keep `.env`, account files, and the database private. Do not run multiple web workers against the same in-memory runner manager; use one app process unless a shared worker/queue deployment is configured.

## Existing CLI

```bash
python main.py
```

The original terminal CLI, runner, protocol code, and database schema are retained. The web dashboard is an additional control surface, not a replacement engine.
