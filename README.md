# TeamDrive

TeamDrive is a secure, self-hosted file manager for teams. It provides private
per-user storage, controlled shared-folder access, administrator approvals,
storage quotas, and upload/download activity logs.

## Run locally

```bash
source venv/bin/activate
uvicorn src.main:app --reload
```

Then open `http://127.0.0.1:8000`.

The supplied `src/.env` uses a local SQLite database by default, so
PostgreSQL is not required for local development. `DATABASE_URL` is required
and is read from `src/.env`. To use PostgreSQL instead, set it there, for
example:

```env
DATABASE_URL=postgresql://username:password@localhost:5432/teamdrive
```

## Storage layout

- `private_files/<username>/` — private files for one user.
- `shared_files/` — shared files, readable and downloadable by approved users
  with the required folder access.
- Root logo (optional) — `logo.svg`, `logo.png`, or `logo.jpeg`; it appears
  across the TeamDrive interface.

Set `USER_FILES_DIR` and `SHARED_FILES_DIR` in `src/.env` to use different
storage locations. The directories are created automatically when needed.

`USER_STORAGE_LIMIT_GB` sets the private-storage quota for every user and
defaults to `10`. Uploads that would exceed the quota are rejected. Shared
storage is managed separately and is not affected by this per-user limit.

Successful uploads and downloads are written to the rotating
`LOG_DIR/activity.log` file (default directory: `logs/`). Each entry includes
the user name, action, file path, and client IP.

## Docker

```bash
docker compose up --build
```

This serves the app at `http://127.0.0.1:8000`, mounts `./private_files` and
`./shared_files` into the container, and stores the SQLite database in a Docker
volume.

## Roles

Regular users can manage only their personal files. Administrators can also
upload, create folders, rename, and delete items in the shared directory.

New self-registered accounts are pending until an administrator approves them.
During approval, the administrator grants read access to either all shared
directories or a selected set of top-level shared directories.

On first startup, the app creates an administrator account with username
`admin` and password `admin`. Change this password immediately after signing
in.

## Environment settings

`src/.env` contains application configuration. Set a strong, unique
`SECRET_KEY` before deploying. `DEBUG` accepts `true`/`false` as well as
`development`/`release`.
