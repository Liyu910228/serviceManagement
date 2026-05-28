from __future__ import annotations

import json
from pathlib import Path

from .database import get_db, one
from .repository import encode_json
from .security import record_audit


REFERENCE_ROOT = Path("C:/Users/liyu1/.codex/skills/cr-snow-server-inventory/references")


def read_reference(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def import_sample_inventory(actor: str = "system") -> dict:
    samples = [
        ("CR Snow Company Server", "company.example.local", "company", REFERENCE_ROOT / "services.md"),
        ("Personal Server", "personal.example.local", "personal", REFERENCE_ROOT / "personal-services.md"),
    ]
    imported = 0
    with get_db() as db:
        for name, host, tag, ref_path in samples:
            existing = one(db, "SELECT id FROM servers WHERE name = ?", (name,))
            if existing:
                continue
            text = read_reference(ref_path)
            cursor = db.execute(
                """
                INSERT INTO servers (name, host, port, username, auth_type, tags, description, last_status)
                VALUES (?, ?, 22, ?, 'password', ?, ?, 'sample')
                """,
                (name, host, "root", encode_json([tag, "sample"]), "Imported sample metadata. Configure real host and credentials before syncing."),
            )
            server_id = cursor.lastrowid
            services = []
            for line in text.splitlines():
                if "|" in line and not line.strip().startswith("|---"):
                    cells = [cell.strip() for cell in line.strip("|").split("|")]
                    if cells and cells[0] and "服务" not in cells[0]:
                        services.append({"unit": cells[0], "active": "unknown", "description": " | ".join(cells[1:])})
            db.execute(
                """
                INSERT INTO service_snapshots
                (server_id, raw_summary, services_json, ports_json, nginx_routes_json, health_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    server_id,
                    text[:20_000],
                    json.dumps(services, ensure_ascii=False),
                    "[]",
                    "[]",
                    json.dumps({"hostname": host, "uptime": "sample import", "disk": []}, ensure_ascii=False),
                ),
            )
            imported += 1
    record_audit(actor, "sample_inventory_imported", "server", None, {"imported": imported})
    return {"imported": imported}

