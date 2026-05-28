# Service Management

本机 Web 服务器服务管理系统。第一版用于管理多台 Linux 服务器，通过 SSH 只读同步 systemd、监听端口、nginx 路由和健康状态。

## Quick Start

1. 复制环境变量模板：

```powershell
Copy-Item .env.example .env
```

2. 修改 `.env` 中的 `ADMIN_PASSWORD` 和 `APP_SECRET_KEY`。

3. 启动后端：

```powershell
.\scripts\start-backend.ps1 -Port 8000
```

4. 启动前端：

```powershell
.\scripts\start-frontend.ps1 -Port 3000 -ApiBase http://127.0.0.1:8000
```

5. 打开 `http://127.0.0.1:3000`，默认管理员账号来自 `.env`：

- `ADMIN_USERNAME`
- `ADMIN_PASSWORD`

## Security Notes

- 不要把真实密码、私钥或 `.env` 提交到仓库。
- SSH 密码和私钥会使用 `APP_SECRET_KEY` 派生密钥后加密保存到 SQLite。
- 同步命令只执行只读采集，不提供启停、重启、部署或配置编辑。
- 日志和接口输出会对 `SECRET`、`TOKEN`、`KEY`、`PASSWORD`、`PASS`、`PWD` 等敏感字段脱敏。

## Useful Commands

```powershell
cd backend
.\.venv\Scripts\pytest
```

```powershell
cd frontend
npm run build
```

## Production Ports

线上部署使用两个本机服务：

- `8888`: nginx 对外提供前端页面，并代理 `/api/*`
- `3008`: FastAPI 服务管理后端，仅监听 `127.0.0.1`

```bash
cd /opt/service-management
python3 -m venv .venv
./.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env
./.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 3008
```

systemd 模板在 `deploy/service-management.service`，nginx 模板在 `deploy/nginx-service-management.conf`。
