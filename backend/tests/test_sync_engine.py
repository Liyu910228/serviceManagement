from app.sync_engine import parse_sync_output


def test_parse_sync_output():
    output = """
__SYSTEMD__
Id=service-management.service
LoadState=loaded
ActiveState=active
SubState=running
Description=服务管理后端
FragmentPath=/etc/systemd/system/service-management.service
ExecStart={ path=/opt/service-management/.venv/bin/uvicorn ; argv[]=/opt/service-management/.venv/bin/uvicorn backend.app.main:app ; }
WorkingDirectory=/opt/service-management
---
Id=ssh.service
LoadState=loaded
ActiveState=active
SubState=running
Description=OpenBSD Secure Shell server
FragmentPath=/usr/lib/systemd/system/ssh.service
ExecStart={ path=/usr/sbin/sshd ; argv[]=/usr/sbin/sshd -D ; }
WorkingDirectory=
---
__PORTS__
Netid State  Recv-Q Send-Q Local Address:Port Peer Address:Port Process
LISTEN 0 511 0.0.0.0:80 0.0.0.0:* users:(("nginx",pid=1,fd=6))
__NGINX__
listen 80;
server_name example.com;
proxy_pass http://127.0.0.1:3000;
__HEALTH__
demo-host
up 1 day
Filesystem Size Used Avail Use% Mounted on
"""
    result = parse_sync_output(output)
    assert result.services[0]["unit"] == "service-management.service"
    assert all(service["unit"] != "ssh.service" for service in result.services)
    assert result.ports[0]["port"] == "80"
    assert result.nginx_routes[0]["server_name"] == "example.com"
    assert result.health["hostname"] == "demo-host"
