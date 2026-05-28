from __future__ import annotations

import json
import re
from sqlite3 import Connection
from urllib.parse import urlparse

from .config import get_settings
from .database import many, one


HIDDEN_SERVICE_PREFIXES = (
    "aegis",
    "aliyun",
    "hbrclient",
    "hbrclientupdater",
)

HIDDEN_SERVICE_TERMS = (
    "/usr/local/aegis/",
    "/usr/local/share/aliyun-assist/",
    "/opt/alibabacloud/hbrclient/",
    "aliyundun",
    "aliyun-service",
    "hbrclient",
)

PURPOSE_BY_SERVICE = {
    "ai-general-training": "AI 通用培训静态站点",
    "cr-snow-image-recognition": "雪花产品图片识别服务",
    "hiveward": "HiveWard 服务",
    "memory-system-backend": "个人记忆系统后端",
    "opencode-login": "OpenCode 自定义登录代理",
    "opencode-web": "OpenCode Web 内部服务",
    "service-management": "服务管理后端",
    "sub2api": "AI API 网关平台",
}

PURPOSE_BY_DESCRIPTION = {
    "AI General Training Static Site": "AI 通用培训静态站点",
    "CR Snow Product Image Recognition": "雪花产品图片识别服务",
    "HiveWard": "HiveWard 服务",
    "OpenCode Custom Login Proxy": "OpenCode 自定义登录代理",
    "OpenCode Web Internal": "OpenCode Web 内部服务",
    "Personal Memory AI backend": "个人记忆系统后端",
    "Service Management Backend": "服务管理后端",
    "Sub2API - AI API Gateway Platform": "AI API 网关平台",
    "服务管理后端": "服务管理后端",
}


def decode_json(value: str | None, default):
    if not value:
        return default
    return json.loads(value)


def encode_json(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def server_from_row(row: dict | None) -> dict | None:
    if not row:
        return None
    server = dict(row)
    server["tags"] = decode_json(server.get("tags"), [])
    server["has_credentials"] = bool(server.pop("encrypted_password", None) or server.pop("encrypted_private_key", None))
    return server


def list_servers(db: Connection) -> list[dict]:
    rows = many(
        db,
        """
        SELECT s.*, c.encrypted_password, c.encrypted_private_key
        FROM servers s
        LEFT JOIN credentials c ON c.server_id = s.id
        ORDER BY s.updated_at DESC, s.id DESC
        """,
    )
    return [server_from_row(row) for row in rows if row]


def get_server(db: Connection, server_id: int) -> dict | None:
    row = one(
        db,
        """
        SELECT s.*, c.encrypted_password, c.encrypted_private_key
        FROM servers s
        LEFT JOIN credentials c ON c.server_id = s.id
        WHERE s.id = ?
        """,
        (server_id,),
    )
    return server_from_row(row)


def latest_snapshot(db: Connection, server_id: int) -> dict | None:
    row = one(
        db,
        "SELECT * FROM service_snapshots WHERE server_id = ? ORDER BY collected_at DESC, id DESC LIMIT 1",
        (server_id,),
    )
    if not row:
        return None
    services = decode_json(row["services_json"], [])
    ports = decode_json(row["ports_json"], [])
    nginx_routes = decode_json(row["nginx_routes_json"], [])
    notes = {
        item["service_key"]: item["note"]
        for item in many(db, "SELECT service_key, note FROM service_notes WHERE server_id = ?", (server_id,))
    }
    server = one(db, "SELECT host FROM servers WHERE id = ?", (server_id,))
    public_host = resolve_public_host(server.get("host") if server else "")
    return {
        "id": row["id"],
        "server_id": row["server_id"],
        "collected_at": row["collected_at"],
        "raw_summary": row["raw_summary"],
        "services": services,
        "ports": ports,
        "nginx_routes": nginx_routes,
        "inventory": build_inventory(services, ports, nginx_routes, notes, public_host),
        "health": decode_json(row["health_json"], {}),
    }


def resolve_public_host(server_host: str) -> str:
    if server_host and server_host not in {"127.0.0.1", "localhost", "::1"}:
        return server_host
    settings = get_settings()
    for origin in settings.frontend_origins:
        parsed = urlparse(origin)
        if parsed.hostname and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            return parsed.hostname
    return server_host or "127.0.0.1"


def build_inventory(services: list[dict], ports: list[dict], nginx_routes: list[dict], notes: dict[str, str], public_host: str) -> list[dict]:
    rows = []
    for service in services:
        if should_hide_service(service):
            continue
        service_key = service.get("unit") or service.get("description") or "unknown"
        matched_ports = sorted(set(match_service_ports(service, ports, nginx_routes)))
        addresses = sorted(set(match_service_addresses(matched_ports, nginx_routes, public_host, ports)))
        rows.append(
            {
                "service_key": service_key,
                "service": service_key.replace(".service", ""),
                "unit": service.get("unit", ""),
                "status": service.get("active") or service.get("sub") or "",
                "port": ", ".join(matched_ports) if matched_ports else "-",
                "purpose": infer_purpose(service),
                "address": ", ".join(addresses) if addresses else "-",
                "note": notes.get(service_key, ""),
            }
        )
    return rows


def should_hide_service(service: dict) -> bool:
    unit = str(service.get("unit", "")).replace(".service", "").lower()
    if unit.startswith(HIDDEN_SERVICE_PREFIXES):
        return True
    text = " ".join(
        str(service.get(key, ""))
        for key in ("description", "fragment_path", "exec_start", "working_directory")
    ).lower()
    return any(term in text for term in HIDDEN_SERVICE_TERMS)


def match_service_ports(service: dict, ports: list[dict], nginx_routes: list[dict]) -> list[str]:
    unit = service.get("unit", "")
    base = unit.replace(".service", "").lower()
    text = " ".join(
        [
            service.get("description", ""),
            service.get("exec_start", ""),
            service.get("working_directory", ""),
            service.get("fragment_path", ""),
        ]
    ).lower()
    found = set(
        re.findall(
            r"(?:--port(?:=|\s+)|-p\s+|port=|http\.server\s+|(?:127\.0\.0\.1|0\.0\.0\.0|localhost):)([1-9][0-9]{1,4})\b",
            text,
            flags=re.IGNORECASE,
        )
    )
    main_pid = str(service.get("main_pid", "")).strip()
    for port in ports:
        process = str(port.get("process", "")).lower()
        pid = str(port.get("pid", "")).strip()
        if main_pid and pid == main_pid:
            found.add(str(port.get("port", "")))
        if base and base in process:
            found.add(str(port.get("port", "")))
    for route in nginx_routes:
        target = " ".join([str(route.get("proxy_pass", "")), str(route.get("root", ""))]).lower()
        if base and base in target:
            found.update(re.findall(r":([1-9][0-9]{1,4})\b", target))
    return [item for item in found if item and item.isdigit() and int(item) <= 65535]


def match_service_addresses(service_ports: list[str], nginx_routes: list[dict], public_host: str, ports: list[dict]) -> list[str]:
    if not service_ports:
        return []

    addresses = []
    for route in nginx_routes:
        route_text = " ".join([str(route.get("listen", "")), str(route.get("proxy_pass", "")), str(route.get("root", ""))])
        if service_ports and not any(f":{port}" in route_text or route.get("listen") == port for port in service_ports):
            continue
        server_name = str(route.get("server_name", "")).strip()
        listen_port = normalize_listen_port(str(route.get("listen", "")))
        host = server_name if server_name and server_name != "_" else public_host
        if listen_port:
            addresses.append(format_http_url(host, listen_port))
    if not addresses:
        public_ports = {str(port.get("port", "")) for port in ports if is_public_bind(str(port.get("local_address", "")))}
        for port in service_ports:
            if port in public_ports:
                addresses.append(format_http_url(public_host, port))
    return addresses


def is_public_bind(local_address: str) -> bool:
    host = local_address.rsplit(":", 1)[0]
    return host in {"0.0.0.0", "*", "[::]"} or host.startswith("[::]")


def normalize_listen_port(value: str) -> str:
    clean = value.replace("default_server", "").strip()
    if not clean:
        return ""
    if clean.startswith("[::]:"):
        clean = clean.replace("[::]:", "", 1)
    if ":" in clean:
        clean = clean.rsplit(":", 1)[-1]
    clean = clean.split()[0].strip()
    return clean if clean.isdigit() else ""


def format_http_url(host: str, port: str) -> str:
    if port == "80":
        return f"http://{host}/"
    if port == "443":
        return f"https://{host}/"
    return f"http://{host}:{port}/"


def infer_purpose(service: dict) -> str:
    service_key = str(service.get("unit") or service.get("description") or "unknown")
    name = service_key.replace(".service", "")
    description = str(service.get("description", "")).strip()
    return PURPOSE_BY_SERVICE.get(name) or PURPOSE_BY_DESCRIPTION.get(description) or description or name.replace("-", " ")
