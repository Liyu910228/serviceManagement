from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


SYSTEMD_DIR = Path("/etc/systemd/system")


def list_local_services(base_dir: Path) -> list[dict[str, Any]]:
    services = []
    for manifest_path in sorted(base_dir.glob("*/*/manifest.json"), reverse=True):
        manifest = load_manifest(manifest_path)
        copy_id = copy_id_from_manifest(manifest_path, manifest)
        unit_name = manifest.get("local_unit_name") or f"copied-{safe_unit_part(copy_id)}.service"
        services.append(
            {
                "copy_id": copy_id,
                "service": service_name(manifest),
                "source_host": manifest.get("source_server", {}).get("host", ""),
                "source_server": manifest.get("source_server", {}).get("name", ""),
                "copied_at": manifest.get("copied_at", ""),
                "target_dir": str(manifest_path.parent),
                "unit_name": unit_name,
                "installed": (SYSTEMD_DIR / unit_name).exists(),
                "status": systemctl_status(unit_name) if (SYSTEMD_DIR / unit_name).exists() else "not-installed",
            }
        )
    return services


def install_local_service(base_dir: Path, copy_id: str) -> dict[str, Any]:
    manifest_path = resolve_manifest(base_dir, copy_id)
    manifest = load_manifest(manifest_path)
    unit_name = f"copied-{safe_unit_part(copy_id)}.service"
    unit_source = find_copied_unit_file(manifest_path.parent, manifest)
    if not unit_source:
        raise RuntimeError("没有找到复制过来的 systemd unit 文件")
    unit_text = unit_source.read_text(encoding="utf-8", errors="replace")
    unit_text = rewrite_unit_paths(unit_text, manifest_path.parent, manifest)
    unit_text = unit_text.replace("[Unit]\n", "[Unit]\n# Managed by Service Management copied-service feature.\n", 1)
    unit_target = SYSTEMD_DIR / unit_name
    unit_target.write_text(unit_text, encoding="utf-8")
    manifest["local_unit_name"] = unit_name
    manifest["local_unit_path"] = str(unit_target)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    run_systemctl(["daemon-reload"])
    return service_action_result(manifest_path, "installed")


def start_local_service(base_dir: Path, copy_id: str) -> dict[str, Any]:
    manifest_path = resolve_manifest(base_dir, copy_id)
    unit_name = ensure_installed(manifest_path)
    run_systemctl(["start", unit_name])
    return service_action_result(manifest_path, "started")


def stop_local_service(base_dir: Path, copy_id: str) -> dict[str, Any]:
    manifest_path = resolve_manifest(base_dir, copy_id)
    unit_name = ensure_installed(manifest_path)
    run_systemctl(["stop", unit_name], allow_failure=True)
    return service_action_result(manifest_path, "stopped")


def delete_local_service(base_dir: Path, copy_id: str) -> dict[str, Any]:
    manifest_path = resolve_manifest(base_dir, copy_id)
    manifest = load_manifest(manifest_path)
    unit_name = manifest.get("local_unit_name") or f"copied-{safe_unit_part(copy_id)}.service"
    unit_path = SYSTEMD_DIR / unit_name
    if unit_path.exists():
        run_systemctl(["stop", unit_name], allow_failure=True)
        unit_path.unlink()
        run_systemctl(["daemon-reload"], allow_failure=True)
    target_dir = manifest_path.parent.resolve()
    base = base_dir.resolve()
    if base not in target_dir.parents:
        raise RuntimeError("复制目录不在允许删除范围内")
    shutil.rmtree(target_dir)
    return {"ok": True, "copy_id": copy_id, "action": "deleted"}


def resolve_manifest(base_dir: Path, copy_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9._-]+__[a-z0-9._-]+", copy_id):
        raise RuntimeError("复制服务 ID 不合法")
    for manifest_path in base_dir.glob("*/*/manifest.json"):
        manifest = load_manifest(manifest_path)
        if copy_id_from_manifest(manifest_path, manifest) == copy_id:
            return manifest_path
    raise RuntimeError("没有找到已复制服务")


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def copy_id_from_manifest(manifest_path: Path, manifest: dict[str, Any]) -> str:
    existing = manifest.get("copy_id")
    if existing:
        return safe_copy_id(str(existing))
    return safe_copy_id(f"{manifest_path.parent.parent.name}__{manifest_path.parent.name}")


def safe_copy_id(value: str) -> str:
    clean = value.lower().replace(".service", "")
    clean = re.sub(r"[^a-z0-9._-]+", "-", clean)
    clean = clean.strip("-")
    if "__" not in clean:
        clean = clean.replace("-", "_", 1)
    return clean


def safe_unit_part(value: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", value.lower()).strip("-")[:180]


def service_name(manifest: dict[str, Any]) -> str:
    unit = manifest.get("service", {}).get("unit")
    if unit:
        return str(unit).replace(".service", "")
    return str(manifest.get("service", {}).get("description") or "service")


def find_copied_unit_file(target_dir: Path, manifest: dict[str, Any]) -> Path | None:
    unit = str(manifest.get("service", {}).get("unit") or "")
    candidates = []
    if unit:
        candidates.append(target_dir / "files" / "etc" / "systemd" / "system" / unit)
    candidates.extend((target_dir / "files" / "etc" / "systemd" / "system").glob("*.service"))
    return next((path for path in candidates if path.exists()), None)


def rewrite_unit_paths(unit_text: str, target_dir: Path, manifest: dict[str, Any]) -> str:
    files_dir = target_dir / "files"
    replacements = {}
    for source_path in manifest.get("source_paths", []):
        if str(source_path).startswith("/etc/systemd/system/"):
            continue
        replacements[str(source_path)] = str(files_dir / str(source_path).lstrip("/"))
    working_directory = str(manifest.get("service", {}).get("working_directory") or "")
    if working_directory:
        replacements[working_directory] = str(files_dir / working_directory.lstrip("/"))
    for source, target in sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True):
        unit_text = unit_text.replace(source, target)
    return unit_text


def ensure_installed(manifest_path: Path) -> str:
    manifest = load_manifest(manifest_path)
    unit_name = manifest.get("local_unit_name") or f"copied-{safe_unit_part(copy_id_from_manifest(manifest_path, manifest))}.service"
    if not (SYSTEMD_DIR / unit_name).exists():
        raise RuntimeError("服务还没有安装，请先点击安装")
    return unit_name


def systemctl_status(unit_name: str) -> str:
    result = subprocess.run(["systemctl", "is-active", unit_name], text=True, capture_output=True, check=False)
    return result.stdout.strip() or "unknown"


def run_systemctl(args: list[str], allow_failure: bool = False) -> None:
    result = subprocess.run(["systemctl", *args], text=True, capture_output=True, check=False)
    if result.returncode != 0 and not allow_failure:
        raise RuntimeError((result.stderr or result.stdout or "systemctl failed").strip())


def service_action_result(manifest_path: Path, action: str) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    unit_name = manifest.get("local_unit_name") or f"copied-{safe_unit_part(copy_id_from_manifest(manifest_path, manifest))}.service"
    return {
        "ok": True,
        "copy_id": copy_id_from_manifest(manifest_path, manifest),
        "action": action,
        "unit_name": unit_name,
        "status": systemctl_status(unit_name) if (SYSTEMD_DIR / unit_name).exists() else "not-installed",
    }
