from app.repository import build_inventory


def test_inventory_filters_cloud_agents_and_builds_chinese_public_urls():
    services = [
        {
            "unit": "aegis.service",
            "active": "active",
            "description": "Aegis Service",
            "exec_start": "/usr/local/aegis/aegis_update/AliYunDunUpdate",
        },
        {
            "unit": "cr-snow-image-recognition.service",
            "active": "active",
            "description": "CR Snow Product Image Recognition",
            "exec_start": "/opt/cr-snow-image-recognition/.venv/bin/python app.py",
            "main_pid": "82047",
        },
    ]
    ports = [
        {
            "local_address": "0.0.0.0:18086",
            "port": "18086",
            "process": 'users:(("python",pid=82047,fd=13))',
            "pid": "82047",
        }
    ]

    inventory = build_inventory(services, ports, [], {}, "8.160.163.200")

    assert [item["service"] for item in inventory] == ["cr-snow-image-recognition"]
    assert inventory[0]["purpose"] == "雪花产品图片识别服务"
    assert inventory[0]["port"] == "18086"
    assert inventory[0]["address"] == "http://8.160.163.200:18086/"


def test_inventory_does_not_treat_every_colon_number_as_a_port():
    services = [
        {
            "unit": "ai-general-training.service",
            "active": "active",
            "description": "AI General Training Static Site",
            "exec_start": "argv[]=/usr/bin/python3 -m http.server 4173 --bind 0.0.0.0 ; timestamp=12:31",
        }
    ]
    ports = [
        {
            "local_address": "0.0.0.0:4173",
            "port": "4173",
            "process": 'users:(("python3",pid=111500,fd=3))',
            "pid": "111500",
        }
    ]

    inventory = build_inventory(services, ports, [], {}, "8.160.163.200")

    assert inventory[0]["port"] == "4173"
