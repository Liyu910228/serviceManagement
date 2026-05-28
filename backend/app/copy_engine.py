from __future__ import annotations

import io
import json
import os
import re
import shlex
import socket
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import paramiko

from .security import decrypt_text, redact_json


SAFE_SOURCE_PREFIXES = ("/opt/", "/srv/", "/var/www/", "/home/", "/data/", "/usr/local/")
MAX_COPY_MB = int(os.getenv("COPY_MAX_MB", "8192"))
ProgressCallback = Callable[[str, int, str], None]


def copy_service_to_local(server: dict, credential: dict, service: dict, base_dir: Path, progress: ProgressCallback | None = None) -> dict[str, Any]:
    progress = progress or (lambda _stage, _percent, _message: None)
    service_name = normalize_service_name(service.get("unit") or service.get("description") or "service")
    progress("preparing", 5, "准备复制任务")
    source_paths = collect_source_paths(service)
    deploy_path = service.get("working_directory", "")
    if not source_paths:
        raise RuntimeError("服务没有可复制的部署目录；请先确认 systemd WorkingDirectory 或部署路径")
    if deploy_path and not is_safe_source_path(deploy_path):
        raise RuntimeError(f"部署目录不在允许复制范围内：{deploy_path}")

    target_dir = build_target_dir(base_dir, server, service_name)
    archive_path = target_dir / "payload.tar.gz"
    files_dir = target_dir / "files"
    manifest_path = target_dir / "manifest.json"
    target_dir.mkdir(parents=True, exist_ok=False)
    files_dir.mkdir(parents=True, exist_ok=True)

    progress("connecting", 15, "连接源服务器")
    client = connect_ssh(server, credential)
    try:
        progress("estimating", 30, "估算远端目录大小")
        size_mb = estimate_remote_size_mb(client, source_paths)
        if size_mb > MAX_COPY_MB:
            raise RuntimeError(f"复制目录约 {size_mb}MB，超过 {MAX_COPY_MB}MB 限制")
        progress("copying", 45, f"复制远端文件，约 {size_mb}MB")
        stream_remote_tar_to_file(client, source_paths, archive_path, size_mb, progress)
    finally:
        client.close()

    progress("saving", 75, "保存压缩包")
    progress("extracting", 85, "解压到本机目录")
    with tarfile.open(archive_path, "r:gz") as tar:
        tar.extractall(files_dir, filter="data")

    manifest = {
        "copy_id": f"{target_dir.parent.name}__{target_dir.name}",
        "source_server": {
            "id": server.get("id"),
            "name": server.get("name"),
            "host": server.get("host"),
            "username": server.get("username"),
        },
        "service": redact_json(service),
        "source_paths": source_paths,
        "estimated_size_mb": size_mb,
        "target_dir": str(target_dir),
        "archive_path": str(archive_path),
        "copied_at": datetime.now(timezone.utc).isoformat(),
        "next_step": "文件已复制到本机归档目录，尚未安装、覆盖 systemd 或启动服务。",
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    progress("completed", 100, "复制完成")
    return {
        "ok": True,
        "service": service_name,
        "source_paths": source_paths,
        "estimated_size_mb": size_mb,
        "target_dir": str(target_dir),
        "manifest_path": str(manifest_path),
    }


def connect_ssh(server: dict, credential: dict) -> paramiko.SSHClient:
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
    except socket.gaierror as exc:
        raise RuntimeError(f"SSH host cannot be resolved: {exc}") from exc
    except (paramiko.SSHException, socket.timeout, OSError) as exc:
        raise RuntimeError(f"SSH copy failed: {exc}") from exc
    return client


def collect_source_paths(service: dict) -> list[str]:
    paths: list[str] = []
    working_directory = str(service.get("working_directory") or "").strip()
    fragment_path = str(service.get("fragment_path") or "").strip()
    if working_directory and is_safe_source_path(working_directory):
        paths.append(working_directory)
    if fragment_path.startswith("/etc/systemd/system/") and fragment_path.endswith(".service"):
        paths.append(fragment_path)
    return dedupe(paths)


def is_safe_source_path(path: str) -> bool:
    clean = path.strip()
    if not clean.startswith("/") or clean in {"/", "/etc", "/usr", "/var", "/home", "/opt"}:
        return False
    if ".." in Path(clean).parts:
        return False
    return clean.startswith(SAFE_SOURCE_PREFIXES)


def estimate_remote_size_mb(client: paramiko.SSHClient, source_paths: list[str]) -> int:
    command = "du -smL -- " + " ".join(shlex.quote(path) for path in source_paths)
    _stdin, stdout, stderr = client.exec_command(command, timeout=60)
    output = stdout.read().decode("utf-8", errors="replace")
    error = stderr.read().decode("utf-8", errors="replace")
    if error.strip() and not output.strip():
        raise RuntimeError(f"无法计算远端目录大小：{error.strip()}")
    total = 0
    for line in output.splitlines():
        match = re.match(r"\s*(\d+)", line)
        if match:
            total += int(match.group(1))
    return total


def read_remote_tar(client: paramiko.SSHClient, source_paths: list[str]) -> bytes:
    relative_paths = [path.lstrip("/") for path in source_paths]
    command = "tar -C / --dereference --warning=no-file-changed --ignore-failed-read -czf - -- " + " ".join(
        shlex.quote(path) for path in relative_paths
    )
    _stdin, stdout, stderr = client.exec_command(command, timeout=300)
    archive = stdout.read()
    error = stderr.read().decode("utf-8", errors="replace")
    exit_code = stdout.channel.recv_exit_status()
    if exit_code not in {0, 1}:
        raise RuntimeError(f"远端打包失败：{error.strip() or exit_code}")
    if not archive:
        raise RuntimeError("远端打包结果为空")
    return archive


def stream_remote_tar_to_file(client: paramiko.SSHClient, source_paths: list[str], archive_path: Path, size_mb: int, progress: ProgressCallback) -> None:
    relative_paths = [path.lstrip("/") for path in source_paths]
    command = "tar -C / --dereference --warning=no-file-changed --ignore-failed-read -czf - -- " + " ".join(
        shlex.quote(path) for path in relative_paths
    )
    _stdin, stdout, stderr = client.exec_command(command, timeout=300)
    expected_bytes = max(size_mb, 1) * 1024 * 1024
    received = 0
    next_update = 0
    with archive_path.open("wb") as archive_file:
        while True:
            chunk = stdout.read(1024 * 1024)
            if not chunk:
                break
            archive_file.write(chunk)
            received += len(chunk)
            received_mb = received // (1024 * 1024)
            if received_mb >= next_update:
                percent = min(74, 45 + int((received / expected_bytes) * 30))
                progress("copying", percent, f"已接收 {received_mb}MB，远端目录约 {size_mb}MB")
                next_update = received_mb + 16
    error = stderr.read().decode("utf-8", errors="replace")
    exit_code = stdout.channel.recv_exit_status()
    if exit_code not in {0, 1}:
        raise RuntimeError(f"远端打包失败：{error.strip() or exit_code}")
    if archive_path.stat().st_size == 0:
        raise RuntimeError("远端打包结果为空")


def build_target_dir(base_dir: Path, server: dict, service_name: str) -> Path:
    server_name = normalize_service_name(f"{server.get('name', 'server')}-{server.get('host', '')}")
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return base_dir / server_name / f"{service_name}-{timestamp}"


def normalize_service_name(value: str) -> str:
    clean = value.replace(".service", "").strip().lower()
    clean = re.sub(r"[^a-z0-9._-]+", "-", clean)
    return clean.strip("-") or "service"


def dedupe(values: list[str]) -> list[str]:
    result = []
    for value in values:
        if value not in result:
            result.append(value)
    return result
