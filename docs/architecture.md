# Architecture

## Overview

The system has a FastAPI backend, a React frontend, and a local SQLite database.

- Frontend calls `/api/*` with a bearer session token.
- Backend stores server metadata, encrypted credentials, latest snapshots, sync history, and audit events.
- Sync workers connect through SSH and run read-only commands.
- A lightweight background scheduler checks servers with enabled intervals.

## Data Flow

1. Admin logs in.
2. Admin adds a Linux server and saves SSH credentials.
3. Admin triggers a manual sync or enables an interval.
4. Backend records a sync run, collects read-only SSH output, parses it, stores a snapshot, and updates server status.
5. UI reads the latest snapshot and sync history.

## Safety Boundaries

- No SSH password or private key is returned by API responses.
- No mutating server command is issued by the sync engine.
- Secrets in command output are redacted before storage.
- The app is designed for local use on `127.0.0.1`.

