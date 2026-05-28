from app.copy_engine import collect_source_paths, is_safe_source_path, normalize_service_name


def test_collect_source_paths_only_allows_app_dirs_and_systemd_unit():
    service = {
        "unit": "demo.service",
        "working_directory": "/opt/demo-app",
        "fragment_path": "/etc/systemd/system/demo.service",
    }

    assert collect_source_paths(service) == ["/opt/demo-app", "/etc/systemd/system/demo.service"]


def test_rejects_broad_system_paths():
    assert is_safe_source_path("/opt/demo") is True
    assert is_safe_source_path("/etc") is False
    assert is_safe_source_path("/usr/bin") is False
    assert is_safe_source_path("/") is False


def test_normalize_service_name():
    assert normalize_service_name("Demo API.service") == "demo-api"
