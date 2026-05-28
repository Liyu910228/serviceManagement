import json

from app import local_service_manager as manager


def test_list_local_services_reads_manifest(tmp_path, monkeypatch):
    systemd = tmp_path / "systemd"
    systemd.mkdir()
    monkeypatch.setattr(manager, "SYSTEMD_DIR", systemd)
    copied = tmp_path / "copied" / "server" / "demo-20260528"
    copied.mkdir(parents=True)
    (copied / "manifest.json").write_text(
        json.dumps(
            {
                "copy_id": "server__demo-20260528",
                "source_server": {"name": "阿里服务器", "host": "8.160.163.200"},
                "service": {"unit": "demo.service"},
                "copied_at": "2026-05-28T00:00:00+00:00",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    services = manager.list_local_services(tmp_path / "copied")

    assert services[0]["copy_id"] == "server__demo-20260528"
    assert services[0]["service"] == "demo"
    assert services[0]["status"] == "not-installed"


def test_install_rewrites_unit_to_copied_file_root(tmp_path, monkeypatch):
    systemd = tmp_path / "systemd"
    systemd.mkdir()
    monkeypatch.setattr(manager, "SYSTEMD_DIR", systemd)
    monkeypatch.setattr(manager, "run_systemctl", lambda *args, **kwargs: None)
    monkeypatch.setattr(manager, "systemctl_status", lambda unit: "inactive")
    copied = tmp_path / "copied" / "server" / "demo-20260528"
    unit_dir = copied / "files" / "etc" / "systemd" / "system"
    unit_dir.mkdir(parents=True)
    app_dir = copied / "files" / "opt" / "demo"
    app_dir.mkdir(parents=True)
    (unit_dir / "demo.service").write_text(
        "[Unit]\nDescription=Demo\n[Service]\nWorkingDirectory=/opt/demo\nExecStart=/opt/demo/run.sh\n",
        encoding="utf-8",
    )
    (copied / "manifest.json").write_text(
        json.dumps(
            {
                "copy_id": "server__demo-20260528",
                "source_paths": ["/opt/demo", "/etc/systemd/system/demo.service"],
                "service": {"unit": "demo.service", "working_directory": "/opt/demo"},
            }
        ),
        encoding="utf-8",
    )

    result = manager.install_local_service(tmp_path / "copied", "server__demo-20260528")

    unit_text = (systemd / result["unit_name"]).read_text(encoding="utf-8")
    assert str(app_dir) in unit_text
    assert result["status"] == "inactive"
