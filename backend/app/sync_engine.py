from __future__ import annotations

import io
import json
import re
import socket
import time
from dataclasses import dataclass
from typing import Any

import paramiko

from .security import decrypt_text, redact_text


SYNC_SCRIPT = r"""
set +o history 2>/dev/null || true
echo "__SYSTEMD__"
for unit in $(systemctl list-units --type=service --all --no-legend --plain 2>/dev/null | awk '{print $1}' | head -n 300); do
  systemctl show "$unit" \
    -p Id \
    -p LoadState \
    -p ActiveState \
    -p SubState \
    -p Description \
    -p FragmentPath \
    -p ExecStart \
    -p MainPID \
    -p WorkingDirectory 2>/dev/null
  echo "---"
done
echo "__PORTS__"
(ss -lntup 2>/dev/null || netstat -lntup 2>/dev/null) | head -n 300
echo "__NGINX__"
if command -v nginx >/dev/null 2>&1; then nginx -T 2>/dev/null | grep -E "server_name|listen|proxy_pass|root " | head -n 200; fi
echo "__HEALTH__"
hostname 2>/dev/null || true
uptime 2>/dev/null || true
df -h / 2>/dev/null || true
"""


@dataclass
class SyncResult:
    services: list[dict[str, Any]]
    ports: list[dict[str, Any]]
    nginx_routes: list[dict[str, Any]]
    health: dict[str, Any]
    raw_summary: str


def split_sections(output: str) -> dict[str, str]:
    sections = {"SYSTEMD": "", "PORTS": "", "NGINX": "", "HEALTH": ""}
    current: str | None = None
    for line in output.splitlines():
        match = re.fullmatch(r"__([A-Z]+)__", line.strip())
        if match:
            current = match.group(1)
            continue
        if current in sections:
            sections[current] += line + "\n"
    return sections


def parse_systemd(text: str) -> list[dict[str, str]]:
    if "Id=" not in text:
        return parse_legacy_systemd(text)

    services: list[dict[str, str]] = []
    for block in re.split(r"^---\s*$", text, flags=re.MULTILINE):
        item: dict[str, str] = {}
        for line in block.splitlines():
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            item[key] = value
        if not item.get("Id", "").endswith(".service"):
            continue
        service = {
            "unit": item.get("Id", ""),
            "load": item.get("LoadState", ""),
            "active": item.get("ActiveState", ""),
            "sub": item.get("SubState", ""),
            "description": item.get("Description", ""),
            "fragment_path": item.get("FragmentPath", ""),
            "exec_start": item.get("ExecStart", ""),
            "main_pid": item.get("MainPID", ""),
            "working_directory": item.get("WorkingDirectory", ""),
        }
        if is_user_deployed_service(service):
            services.append(service)
    return services


def is_user_deployed_service(service: dict[str, str]) -> bool:
    unit = service.get("unit", "")
    fragment_path = service.get("fragment_path", "")
    exec_start = service.get("exec_start", "")
    working_directory = service.get("working_directory", "")
    combined = " ".join([fragment_path, exec_start, working_directory])

    system_units = {
        "aegis.service",
        "aliyun.service",
        "apparmor.service",
        "cron.service",
        "dbus.service",
        "getty@tty1.service",
        "nginx.service",
        "polkit.service",
        "rsyslog.service",
        "ssh.service",
        "systemd-journald.service",
        "systemd-logind.service",
        "systemd-networkd.service",
        "systemd-resolved.service",
        "systemd-timesyncd.service",
        "kmod-static-nodes.service",
        "nv_gpu_shutdown_pm.service",
        "tat_agent.service",
        "ufw.service",
        "unattended-upgrades.service",
    }
    system_prefixes = (
        "aegis",
        "aliyun",
        "apt-",
        "cloud-",
        "console-",
        "dbus-",
        "dpkg-",
        "getty@",
        "networkd-",
        "snap.",
        "systemd-",
        "tat_",
        "user@",
    )
    vendor_agent_terms = (
        "/usr/local/aegis/",
        "/usr/local/share/aliyun-assist/",
        "/opt/alibabacloud/hbrclient/",
        "aliyundun",
        "aliyun-service",
        "hbrclient",
    )

    if unit in system_units or unit.startswith(system_prefixes):
        return False
    if any(term in combined.lower() for term in vendor_agent_terms):
        return False

    if fragment_path.startswith("/etc/systemd/system/"):
        return True

    app_paths = ("/opt/", "/srv/", "/var/www/", "/data/", "/home/", "/usr/local/")
    if any(path in combined for path in app_paths):
        return True

    known_app_terms = ("node", "uvicorn", "gunicorn", "pm2", "docker compose", "java -jar")
    return any(term in combined.lower() for term in known_app_terms)


def parse_legacy_systemd(text: str) -> list[dict[str, str]]:
    services: list[dict[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or ".service" not in line or line.startswith("UNIT "):
            continue
        parts = re.split(r"\s+", line, maxsplit=4)
        if len(parts) < 4:
            continue
        service = (
            {
                "unit": parts[0],
                "load": parts[1],
                "active": parts[2],
                "sub": parts[3],
                "description": parts[4] if len(parts) > 4 else "",
            }
        )
        if is_user_deployed_service(service):
            services.append(service)
    return services


def parse_ports(text: str) -> list[dict[str, str]]:
    ports: list[dict[str, str]] = []
    for line in text.splitlines():
        if not line.strip() or line.lower().startswith(("state", "proto")):
            continue
        parts = re.split(r"\s+", line.strip())
        local = next((part for part in parts if ":" in part and not part.startswith("users:")), "")
        if not local:
            continue
        process = next((part for part in parts if "users:" in part), "")
        port = local.rsplit(":", 1)[-1]
        if not port.isdigit():
            continue
        pid_match = re.search(r"pid=(\d+)", process)
        ports.append({"local_address": local, "port": port, "process": process, "pid": pid_match.group(1) if pid_match else ""})
    return ports


def parse_nginx(text: str) -> list[dict[str, str]]:
    routes: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in text.splitlines():
        clean = line.strip().rstrip(";")
        if clean.startswith("listen "):
            if current:
                routes.append(current)
            current = {"listen": clean.replace("listen ", "", 1), "server_name": "", "proxy_pass": "", "root": ""}
        elif clean.startswith("server_name "):
            current["server_name"] = clean.replace("server_name ", "", 1)
        elif clean.startswith("proxy_pass "):
            current["proxy_pass"] = clean.replace("proxy_pass ", "", 1)
        elif clean.startswith("root "):
            current["root"] = clean.replace("root ", "", 1)
    if current:
        routes.append(current)
    return routes


def parse_health(text: str) -> dict[str, Any]:
    lines = [line for line in text.splitlines() if line.strip()]
    return {
        "hostname": lines[0] if lines else "",
        "uptime": lines[1] if len(lines) > 1 else "",
        "disk": lines[2:] if len(lines) > 2 else [],
    }


def parse_sync_output(output: str) -> SyncResult:
    safe_output = redact_text(output)
    sections = split_sections(safe_output)
    return SyncResult(
        services=parse_systemd(sections["SYSTEMD"]),
        ports=parse_ports(sections["PORTS"]),
        nginx_routes=parse_nginx(sections["NGINX"]),
        health=parse_health(sections["HEALTH"]),
        raw_summary=safe_output[:20_000],
    )


def run_ssh_sync(server: dict, credential: dict) -> SyncResult:
    password = decrypt_text(credential.get("encrypted_password"))
    private_key = decrypt_text(credential.get("encrypted_private_key"))
    passphrase = decrypt_text(credential.get("encrypted_passphrase"))

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    connect_kwargs: dict[str, Any] = {
        "hostname": server["host"],
        "port": server["port"],
        "username": server["username"],
        "timeout": 10,
        "banner_timeout": 10,
        "auth_timeout": 10,
    }
    if private_key:
        connect_kwargs["pkey"] = paramiko.RSAKey.from_private_key(io.StringIO(private_key), password=passphrase)
    else:
        connect_kwargs["password"] = password

    try:
        client.connect(**connect_kwargs)
        _stdin, stdout, stderr = client.exec_command(SYNC_SCRIPT, timeout=30)
        output = stdout.read().decode("utf-8", errors="replace")
        error = stderr.read().decode("utf-8", errors="replace")
        if error.strip():
            output += "\n__ERROR__\n" + error
        return parse_sync_output(output)
    except socket.gaierror as exc:
        raise RuntimeError(f"SSH host cannot be resolved. Use an IP address or DNS name, not a cloud instance ID. Detail: {exc}") from exc
    except (paramiko.SSHException, socket.timeout, OSError) as exc:
        raise RuntimeError(f"SSH sync failed: {exc}") from exc
    finally:
        client.close()


def result_to_db_payload(result: SyncResult) -> tuple[str, str, str, str, str]:
    return (
        result.raw_summary,
        json.dumps(result.services, ensure_ascii=False),
        json.dumps(result.ports, ensure_ascii=False),
        json.dumps(result.nginx_routes, ensure_ascii=False),
        json.dumps(result.health, ensure_ascii=False),
    )


def elapsed_ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)
