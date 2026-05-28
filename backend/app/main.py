from __future__ import annotations

import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .copy_engine import copy_service_to_local
from .database import get_db, init_db, many, one
from .local_service_manager import delete_local_service, install_local_service, list_local_services, start_local_service, stop_local_service
from .repository import encode_json, get_server, latest_snapshot, list_servers
from .sample_import import import_sample_inventory
from .schemas import CopyServiceRequest, CredentialUpdate, LoginRequest, LoginResponse, ServerCreate, ServerUpdate, ServiceNoteUpdate, SyncRequest
from .security import create_session, encrypt_text, get_session_username, iso_now, parse_dt, record_audit, utc_now
from .sync_engine import elapsed_ms, result_to_db_payload, run_ssh_sync


settings = get_settings()
COPIED_SERVICES_DIR = Path(__file__).resolve().parents[2] / "copied-services"
COPY_JOBS: dict[str, dict] = {}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    task = asyncio.create_task(scheduler_loop())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="Service Management API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def require_user(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing session token")
    username = get_session_username(authorization.replace("Bearer ", "", 1))
    if not username:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")
    return username


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest) -> LoginResponse:
    settings = get_settings()
    now = utc_now()
    with get_db() as db:
        failure = one(db, "SELECT * FROM login_failures WHERE username = ?", (payload.username,))
        if failure and failure.get("locked_until") and parse_dt(failure["locked_until"]) and parse_dt(failure["locked_until"]) > now:
            raise HTTPException(status_code=429, detail="Too many failed login attempts")

        if payload.username != settings.admin_username or payload.password != settings.admin_password:
            count = int(failure["count"]) + 1 if failure else 1
            locked_until = None
            if count >= settings.login_max_failures:
                locked_until = (now + timedelta(minutes=settings.login_lock_minutes)).isoformat()
            db.execute(
                """
                INSERT INTO login_failures (username, count, locked_until, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(username) DO UPDATE SET count = excluded.count, locked_until = excluded.locked_until, updated_at = excluded.updated_at
                """,
                (payload.username, count, locked_until, now.isoformat()),
            )
            record_audit(payload.username, "login_failed", "auth", None, {})
            raise HTTPException(status_code=401, detail="Invalid username or password")

        db.execute("DELETE FROM login_failures WHERE username = ?", (payload.username,))

    token = create_session(payload.username)
    record_audit(payload.username, "login_success", "auth", None, {})
    return LoginResponse(token=token, username=payload.username)


@app.get("/api/servers")
def api_list_servers(_user: str = Depends(require_user)) -> list[dict]:
    with get_db() as db:
        return list_servers(db)


@app.post("/api/servers")
def api_create_server(payload: ServerCreate, user: str = Depends(require_user)) -> dict:
    with get_db() as db:
        cursor = db.execute(
            """
            INSERT INTO servers (name, host, port, username, auth_type, tags, description, sync_interval_minutes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name,
                payload.host,
                payload.port,
                payload.username,
                payload.auth_type,
                encode_json(payload.tags),
                payload.description,
                payload.sync_interval_minutes,
                iso_now(),
            ),
        )
        server_id = cursor.lastrowid
        server = get_server(db, server_id)
    record_audit(user, "server_created", "server", str(server_id), {"name": payload.name, "host": payload.host})
    return server


@app.put("/api/servers/{server_id}")
def api_update_server(server_id: int, payload: ServerUpdate, user: str = Depends(require_user)) -> dict:
    with get_db() as db:
        if not get_server(db, server_id):
            raise HTTPException(status_code=404, detail="Server not found")
        db.execute(
            """
            UPDATE servers
            SET name = ?, host = ?, port = ?, username = ?, auth_type = ?, tags = ?, description = ?,
                sync_interval_minutes = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                payload.name,
                payload.host,
                payload.port,
                payload.username,
                payload.auth_type,
                encode_json(payload.tags),
                payload.description,
                payload.sync_interval_minutes,
                iso_now(),
                server_id,
            ),
        )
        server = get_server(db, server_id)
    record_audit(user, "server_updated", "server", str(server_id), {"name": payload.name, "host": payload.host})
    return server


@app.delete("/api/servers/{server_id}")
def api_delete_server(server_id: int, user: str = Depends(require_user)) -> dict:
    with get_db() as db:
        if not get_server(db, server_id):
            raise HTTPException(status_code=404, detail="Server not found")
        db.execute("DELETE FROM servers WHERE id = ?", (server_id,))
    record_audit(user, "server_deleted", "server", str(server_id), {})
    return {"ok": True}


@app.post("/api/servers/{server_id}/credentials")
def api_save_credentials(server_id: int, payload: CredentialUpdate, user: str = Depends(require_user)) -> dict:
    with get_db() as db:
        if not get_server(db, server_id):
            raise HTTPException(status_code=404, detail="Server not found")
        db.execute(
            """
            INSERT INTO credentials (server_id, encrypted_password, encrypted_private_key, encrypted_passphrase, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(server_id) DO UPDATE SET
                encrypted_password = excluded.encrypted_password,
                encrypted_private_key = excluded.encrypted_private_key,
                encrypted_passphrase = excluded.encrypted_passphrase,
                updated_at = excluded.updated_at
            """,
            (
                server_id,
                encrypt_text(payload.password),
                encrypt_text(payload.private_key),
                encrypt_text(payload.passphrase),
                iso_now(),
            ),
        )
    record_audit(user, "credentials_saved", "server", str(server_id), {"has_password": bool(payload.password), "has_private_key": bool(payload.private_key)})
    return {"ok": True}


@app.post("/api/servers/{server_id}/sync")
def api_sync_server(server_id: int, payload: SyncRequest, user: str = Depends(require_user)) -> dict:
    result = perform_sync(server_id, payload.trigger_type)
    record_audit(user, "sync_triggered", "server", str(server_id), {"status": result["status"]})
    return result


@app.get("/api/servers/{server_id}/services")
def api_services(server_id: int, _user: str = Depends(require_user)) -> dict:
    with get_db() as db:
        if not get_server(db, server_id):
            raise HTTPException(status_code=404, detail="Server not found")
        return latest_snapshot(db, server_id) or {"server_id": server_id, "services": [], "ports": [], "nginx_routes": [], "inventory": [], "health": {}, "raw_summary": ""}


@app.put("/api/servers/{server_id}/service-notes/{service_key:path}")
def api_save_service_note(server_id: int, service_key: str, payload: ServiceNoteUpdate, user: str = Depends(require_user)) -> dict:
    with get_db() as db:
        if not get_server(db, server_id):
            raise HTTPException(status_code=404, detail="Server not found")
        db.execute(
            """
            INSERT INTO service_notes (server_id, service_key, note, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(server_id, service_key) DO UPDATE SET
                note = excluded.note,
                updated_at = excluded.updated_at
            """,
            (server_id, service_key, payload.note, iso_now()),
        )
    record_audit(user, "service_note_saved", "service", f"{server_id}:{service_key}", {"note_length": len(payload.note)})
    return {"ok": True, "service_key": service_key, "note": payload.note}


@app.post("/api/servers/{server_id}/copy-service")
def api_copy_service(server_id: int, payload: CopyServiceRequest, background_tasks: BackgroundTasks, user: str = Depends(require_user)) -> dict:
    with get_db() as db:
        server = get_server(db, server_id)
        if not server:
            raise HTTPException(status_code=404, detail="Server not found")
        credential = one(db, "SELECT * FROM credentials WHERE server_id = ?", (server_id,))
        if not credential:
            raise HTTPException(status_code=400, detail="SSH credentials are not configured")
        snapshot = one(db, "SELECT services_json FROM service_snapshots WHERE server_id = ? ORDER BY collected_at DESC, id DESC LIMIT 1", (server_id,))
        if not snapshot:
            raise HTTPException(status_code=400, detail="请先同步服务清单")
        services = json.loads(snapshot["services_json"])
    service = next((item for item in services if (item.get("unit") or item.get("description")) == payload.service_key), None)
    if not service:
        raise HTTPException(status_code=404, detail="Service not found in latest snapshot")
    job_id = uuid.uuid4().hex
    service_name = (service.get("unit") or service.get("description") or payload.service_key).replace(".service", "")
    COPY_JOBS[job_id] = {
        "job_id": job_id,
        "server_id": server_id,
        "service_key": payload.service_key,
        "service": service_name,
        "source_server": server.get("name"),
        "source_host": server.get("host"),
        "status": "running",
        "stage": "queued",
        "percent": 1,
        "message": "等待复制",
        "created_at": iso_now(),
        "updated_at": iso_now(),
    }
    background_tasks.add_task(run_copy_service_job, job_id, server, credential, service, user, server_id, payload.service_key)
    record_audit(user, "service_copy_started", "service", f"{server_id}:{payload.service_key}", {"job_id": job_id})
    return COPY_JOBS[job_id]


@app.get("/api/copy-jobs")
def api_copy_jobs(_user: str = Depends(require_user)) -> list[dict]:
    return sorted(COPY_JOBS.values(), key=lambda item: item.get("created_at", ""), reverse=True)[:50]


@app.get("/api/local-services")
def api_local_services(_user: str = Depends(require_user)) -> list[dict]:
    return list_local_services(COPIED_SERVICES_DIR)


@app.post("/api/local-services/{copy_id}/install")
def api_install_local_service(copy_id: str, user: str = Depends(require_user)) -> dict:
    result = local_service_action(copy_id, "install", install_local_service)
    record_audit(user, "local_service_installed", "service", copy_id, result)
    return result


@app.post("/api/local-services/{copy_id}/start")
def api_start_local_service(copy_id: str, user: str = Depends(require_user)) -> dict:
    result = local_service_action(copy_id, "start", start_local_service)
    record_audit(user, "local_service_started", "service", copy_id, result)
    return result


@app.post("/api/local-services/{copy_id}/stop")
def api_stop_local_service(copy_id: str, user: str = Depends(require_user)) -> dict:
    result = local_service_action(copy_id, "stop", stop_local_service)
    record_audit(user, "local_service_stopped", "service", copy_id, result)
    return result


@app.delete("/api/local-services/{copy_id}")
def api_delete_local_service(copy_id: str, user: str = Depends(require_user)) -> dict:
    result = local_service_action(copy_id, "delete", delete_local_service)
    record_audit(user, "local_service_deleted", "service", copy_id, result)
    return result


@app.get("/api/servers/{server_id}/sync-runs")
def api_sync_runs(server_id: int, _user: str = Depends(require_user)) -> list[dict]:
    with get_db() as db:
        return many(db, "SELECT * FROM sync_runs WHERE server_id = ? ORDER BY started_at DESC LIMIT 50", (server_id,))


@app.get("/api/audit-events")
def api_audit_events(_user: str = Depends(require_user)) -> list[dict]:
    with get_db() as db:
        rows = many(db, "SELECT * FROM audit_events ORDER BY created_at DESC LIMIT 100")
    for row in rows:
        row["details"] = json.loads(row["details"])
    return rows


@app.post("/api/import-samples")
def api_import_samples(user: str = Depends(require_user)) -> dict:
    return import_sample_inventory(user)


frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")


def perform_sync(server_id: int, trigger_type: str) -> dict:
    start = time.perf_counter()
    with get_db() as db:
        server = get_server(db, server_id)
        if not server:
            raise HTTPException(status_code=404, detail="Server not found")
        credential = one(db, "SELECT * FROM credentials WHERE server_id = ?", (server_id,))
        cursor = db.execute(
            "INSERT INTO sync_runs (server_id, trigger_type, status) VALUES (?, ?, 'running')",
            (server_id, trigger_type),
        )
        run_id = cursor.lastrowid

    try:
        if not credential:
            raise RuntimeError("SSH credentials are not configured")
        result = run_ssh_sync(server, credential)
        raw_summary, services_json, ports_json, nginx_json, health_json = result_to_db_payload(result)
        duration = elapsed_ms(start)
        with get_db() as db:
            db.execute(
                """
                INSERT INTO service_snapshots
                (server_id, raw_summary, services_json, ports_json, nginx_routes_json, health_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (server_id, raw_summary, services_json, ports_json, nginx_json, health_json),
            )
            db.execute(
                "UPDATE sync_runs SET status = 'success', finished_at = ?, duration_ms = ? WHERE id = ?",
                (iso_now(), duration, run_id),
            )
            db.execute(
                "UPDATE servers SET last_status = 'online', last_synced_at = ?, updated_at = ? WHERE id = ?",
                (iso_now(), iso_now(), server_id),
            )
        return {"run_id": run_id, "status": "success", "duration_ms": duration}
    except Exception as exc:
        duration = elapsed_ms(start)
        with get_db() as db:
            db.execute(
                "UPDATE sync_runs SET status = 'failed', finished_at = ?, duration_ms = ?, error_message = ? WHERE id = ?",
                (iso_now(), duration, str(exc), run_id),
            )
            db.execute("UPDATE servers SET last_status = 'error', updated_at = ? WHERE id = ?", (iso_now(), server_id))
        return {"run_id": run_id, "status": "failed", "duration_ms": duration, "error_message": str(exc)}


def local_service_action(copy_id: str, action: str, handler) -> dict:
    try:
        return handler(COPIED_SERVICES_DIR, copy_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def update_copy_job(job_id: str, **fields) -> None:
    job = COPY_JOBS.get(job_id)
    if not job:
        return
    job.update(fields)
    job["updated_at"] = iso_now()


def run_copy_service_job(job_id: str, server: dict, credential: dict, service: dict, user: str, server_id: int, service_key: str) -> None:
    def progress(stage: str, percent: int, message: str) -> None:
        update_copy_job(job_id, stage=stage, percent=percent, message=message)

    try:
        result = copy_service_to_local(server, credential, service, COPIED_SERVICES_DIR, progress)
        update_copy_job(
            job_id,
            status="success",
            stage="completed",
            percent=100,
            message="复制完成",
            result=result,
            target_dir=result.get("target_dir"),
        )
        record_audit(user, "service_copied_to_local", "service", f"{server_id}:{service_key}", {"job_id": job_id, **result})
    except Exception as exc:
        update_copy_job(
            job_id,
            status="failed",
            stage="failed",
            percent=100,
            message=str(exc),
            error_message=str(exc),
        )
        record_audit(user, "service_copy_failed", "service", f"{server_id}:{service_key}", {"job_id": job_id, "error": str(exc)})


async def scheduler_loop() -> None:
    while True:
        await asyncio.sleep(60)
        with get_db() as db:
            servers = many(db, "SELECT * FROM servers WHERE sync_interval_minutes IS NOT NULL")
        now = utc_now()
        for server in servers:
            interval = int(server["sync_interval_minutes"] or 0)
            if interval <= 0:
                continue
            last = parse_dt(server.get("last_synced_at"))
            if last and (now - last).total_seconds() < interval * 60:
                continue
            await asyncio.to_thread(perform_sync, int(server["id"]), "scheduled")
