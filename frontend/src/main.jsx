import React, { useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity,
  AlertCircle,
  Clock,
  Copy,
  Database,
  KeyRound,
  ListRestart,
  Lock,
  Play,
  Plus,
  RefreshCw,
  Search,
  Server,
  ShieldCheck,
  Square,
  Terminal,
  Trash2,
} from 'lucide-react';
import './styles.css';

const API_BASE = import.meta.env.VITE_API_BASE || '';
const SESSION_KEY = 'service-management-session';
const SESSION_EXPIRED_EVENT = 'service-management-session-expired';

function apiClient(token) {
  async function request(path, options = {}) {
    const response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(options.headers || {}),
      },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (response.status === 401) {
        localStorage.removeItem(SESSION_KEY);
        window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT, {
          detail: data.detail || '登录已过期，请重新登录',
        }));
      }
      throw new Error(data.detail || '请求失败');
    }
    return data;
  }
  return {
    request,
    login: (payload) => request('/api/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
    servers: () => request('/api/servers'),
    createServer: (payload) => request('/api/servers', { method: 'POST', body: JSON.stringify(payload) }),
    updateServer: (id, payload) => request(`/api/servers/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
    deleteServer: (id) => request(`/api/servers/${id}`, { method: 'DELETE' }),
    saveCredentials: (id, payload) => request(`/api/servers/${id}/credentials`, { method: 'POST', body: JSON.stringify(payload) }),
    sync: (id) => request(`/api/servers/${id}/sync`, { method: 'POST', body: JSON.stringify({ trigger_type: 'manual' }) }),
    services: (id) => request(`/api/servers/${id}/services`),
    copyService: (id, serviceKey) => request(`/api/servers/${id}/copy-service`, { method: 'POST', body: JSON.stringify({ service_key: serviceKey }) }),
    copyJobs: () => request('/api/copy-jobs'),
    saveServiceNote: (id, serviceKey, note) => request(`/api/servers/${id}/service-notes/${encodeURIComponent(serviceKey)}`, { method: 'PUT', body: JSON.stringify({ note }) }),
    syncRuns: (id) => request(`/api/servers/${id}/sync-runs`),
    localServices: () => request('/api/local-services'),
    installLocalService: (copyId) => request(`/api/local-services/${encodeURIComponent(copyId)}/install`, { method: 'POST' }),
    startLocalService: (copyId) => request(`/api/local-services/${encodeURIComponent(copyId)}/start`, { method: 'POST' }),
    stopLocalService: (copyId) => request(`/api/local-services/${encodeURIComponent(copyId)}/stop`, { method: 'POST' }),
    deleteLocalService: (copyId) => request(`/api/local-services/${encodeURIComponent(copyId)}`, { method: 'DELETE' }),
    audit: () => request('/api/audit-events'),
    importSamples: () => request('/api/import-samples', { method: 'POST' }),
  };
}

function Login({ onLogin, notice }) {
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setLoading(true);
    setError('');
    try {
      const data = await apiClient().login({ username, password });
      onLogin(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="login-shell">
      <section className="login-visual">
        <div className="signal-grid">
          {Array.from({ length: 24 }).map((_, index) => (
            <span key={index} />
          ))}
        </div>
        <div className="login-copy">
          <div className="mark"><Server size={26} /></div>
          <h1>服务器服务管理</h1>
          <p>只读同步用户部署服务、端口、地址和健康状态，凭证本地加密保存。</p>
        </div>
      </section>
      <section className="login-panel">
        <form onSubmit={submit} className="auth-card">
          <div>
            <h2>管理员登录</h2>
            <p>使用 `.env` 中配置的账号进入管理台。</p>
          </div>
          <label>
            账号
            <input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" />
          </label>
          <label>
            密码
            <input value={password} onChange={(event) => setPassword(event.target.value)} type="password" autoComplete="current-password" />
          </label>
          {notice && !error && <div className="notice"><ShieldCheck size={16} />{notice}</div>}
          {error && <div className="error-line"><AlertCircle size={16} />{error}</div>}
          <button className="primary-btn" disabled={loading}>
            <Lock size={16} />{loading ? '登录中' : '登录'}
          </button>
        </form>
      </section>
    </main>
  );
}

function ServerForm({ onSubmit, active }) {
  const [form, setForm] = useState({
    name: active?.name || '',
    host: active?.host || '',
    port: active?.port || 22,
    username: active?.username || 'root',
    auth_type: active?.auth_type || 'password',
    tags: active?.tags?.join(',') || '',
    description: active?.description || '',
    sync_interval_minutes: active?.sync_interval_minutes || '',
    password: '',
    private_key: '',
    passphrase: '',
  });

  useEffect(() => {
    setForm({
      name: active?.name || '',
      host: active?.host || '',
      port: active?.port || 22,
      username: active?.username || 'root',
      auth_type: active?.auth_type || 'password',
      tags: active?.tags?.join(',') || '',
      description: active?.description || '',
      sync_interval_minutes: active?.sync_interval_minutes || '',
      password: '',
      private_key: '',
      passphrase: '',
    });
  }, [active]);

  function update(key, value) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  function submit(event) {
    event.preventDefault();
    onSubmit({
      server: {
        name: form.name,
        host: form.host,
        port: Number(form.port),
        username: form.username,
        auth_type: form.auth_type,
        tags: form.tags.split(',').map((item) => item.trim()).filter(Boolean),
        description: form.description,
        sync_interval_minutes: form.sync_interval_minutes ? Number(form.sync_interval_minutes) : null,
      },
      credentials: {
        password: form.password || null,
        private_key: form.private_key || null,
        passphrase: form.passphrase || null,
      },
    });
  }

  return (
    <form className="panel-form" onSubmit={submit}>
      <div className="form-grid">
        <label>名称<input required value={form.name} onChange={(event) => update('name', event.target.value)} /></label>
        <label>主机<input required value={form.host} onChange={(event) => update('host', event.target.value)} placeholder="公网 IP / 内网 IP / 域名，不填实例 ID" /></label>
        <label>端口<input type="number" min="1" max="65535" value={form.port} onChange={(event) => update('port', event.target.value)} /></label>
        <label>用户名<input required value={form.username} onChange={(event) => update('username', event.target.value)} /></label>
        <label>认证方式
          <select value={form.auth_type} onChange={(event) => update('auth_type', event.target.value)}>
            <option value="password">密码</option>
            <option value="private_key">私钥</option>
          </select>
        </label>
        <label>自动同步
          <select value={form.sync_interval_minutes} onChange={(event) => update('sync_interval_minutes', event.target.value)}>
            <option value="">关闭</option>
            <option value="5">每 5 分钟</option>
            <option value="15">每 15 分钟</option>
            <option value="60">每 60 分钟</option>
          </select>
        </label>
      </div>
      <label>标签<input value={form.tags} onChange={(event) => update('tags', event.target.value)} placeholder="prod, nginx" /></label>
      <label>说明<textarea value={form.description} onChange={(event) => update('description', event.target.value)} rows="3" /></label>
      <div className="credential-inline">
        <div className="notice"><ShieldCheck size={16} />这里填写 SSH 登录凭证，保存后不会回显。</div>
        {form.auth_type === 'password' ? (
          <label>SSH 密码<input type="password" value={form.password} onChange={(event) => update('password', event.target.value)} autoComplete="new-password" /></label>
        ) : (
          <>
            <label>SSH 私钥<textarea value={form.private_key} onChange={(event) => update('private_key', event.target.value)} rows="5" /></label>
            <label>私钥口令<input type="password" value={form.passphrase} onChange={(event) => update('passphrase', event.target.value)} autoComplete="new-password" /></label>
          </>
        )}
      </div>
      <button className="primary-btn"><Plus size={16} />{active ? '保存服务器' : '新增服务器'}</button>
    </form>
  );
}

function CredentialForm({ server, onSave }) {
  const [password, setPassword] = useState('');
  const [privateKey, setPrivateKey] = useState('');
  const [passphrase, setPassphrase] = useState('');

  function submit(event) {
    event.preventDefault();
    onSave(server.id, { password: password || null, private_key: privateKey || null, passphrase: passphrase || null });
    setPassword('');
    setPrivateKey('');
    setPassphrase('');
  }

  return (
    <form className="panel-form" onSubmit={submit}>
      <div className="notice"><ShieldCheck size={16} />已保存凭证不会回显；留空提交会清除对应凭证。</div>
      <label>SSH 密码<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} /></label>
      <label>SSH 私钥<textarea value={privateKey} onChange={(event) => setPrivateKey(event.target.value)} rows="5" /></label>
      <label>私钥口令<input type="password" value={passphrase} onChange={(event) => setPassphrase(event.target.value)} /></label>
      <button className="secondary-btn"><KeyRound size={16} />保存凭证</button>
    </form>
  );
}

function Dashboard() {
  const saved = JSON.parse(localStorage.getItem(SESSION_KEY) || 'null');
  const [session, setSession] = useState(saved);
  const [servers, setServers] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [snapshot, setSnapshot] = useState(null);
  const [runs, setRuns] = useState([]);
  const [audit, setAudit] = useState([]);
  const [localServices, setLocalServices] = useState([]);
  const [copyJobs, setCopyJobs] = useState([]);
  const [query, setQuery] = useState('');
  const [message, setMessage] = useState('');
  const [authNotice, setAuthNotice] = useState('');
  const [editing, setEditing] = useState(false);
  const [copyingKey, setCopyingKey] = useState('');
  const [localBusy, setLocalBusy] = useState('');
  const client = useMemo(() => apiClient(session?.token), [session]);

  const selected = servers.find((server) => server.id === selectedId) || servers[0];
  const filteredInventory = (snapshot?.inventory || []).filter((item) => JSON.stringify(item).toLowerCase().includes(query.toLowerCase()));
  const visibleCopyJobs = copyJobs.filter((job) => job.status === 'running' || job.status === 'failed');

  function setLoggedIn(data) {
    localStorage.setItem(SESSION_KEY, JSON.stringify(data));
    setSession(data);
    setMessage('');
    setAuthNotice('');
  }

  function expireSession(detail = '登录已过期，请重新登录') {
    localStorage.removeItem(SESSION_KEY);
    setSession(null);
    setServers([]);
    setSelectedId(null);
    setSnapshot(null);
    setRuns([]);
    setAudit([]);
    setLocalServices([]);
    setCopyJobs([]);
    setMessage(detail);
    setAuthNotice(detail);
  }

  async function loadAll() {
    if (!session) return;
    const serverList = await client.servers();
    setServers(serverList);
    if (!selectedId && serverList[0]) setSelectedId(serverList[0].id);
    const [events, copied, jobs] = await Promise.all([client.audit(), client.localServices(), client.copyJobs()]);
    setAudit(events);
    setLocalServices(copied);
    setCopyJobs(jobs);
  }

  async function loadDetails(id) {
    if (!id || !session) return;
    const [serviceData, runData] = await Promise.all([client.services(id), client.syncRuns(id)]);
    setSnapshot(serviceData);
    setRuns(runData);
  }

  useEffect(() => {
    loadAll().catch((err) => setMessage(err.message));
  }, [session]);

  useEffect(() => {
    function handleSessionExpired(event) {
      expireSession(event.detail);
    }
    window.addEventListener(SESSION_EXPIRED_EVENT, handleSessionExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, handleSessionExpired);
  }, []);

  useEffect(() => {
    loadDetails(selected?.id).catch((err) => setMessage(err.message));
  }, [selected?.id, session]);

  useEffect(() => {
    if (!session) return undefined;
    const hasRunningJob = copyJobs.some((job) => job.status === 'running');
    if (!hasRunningJob) return undefined;
    const timer = window.setInterval(async () => {
      try {
        const [jobs, copied] = await Promise.all([client.copyJobs(), client.localServices()]);
        setCopyJobs(jobs);
        setLocalServices(copied);
      } catch (err) {
        setMessage(err.message);
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [session, copyJobs, client]);

  async function saveServer(payload) {
    try {
      const { server, credentials } = payload;
      let target;
      if (editing && selected) {
        target = await client.updateServer(selected.id, server);
      } else {
        target = await client.createServer(server);
        setSelectedId(target.id);
      }
      if (credentials.password || credentials.private_key || credentials.passphrase) {
        await client.saveCredentials(target.id, credentials);
      }
      setEditing(false);
      setMessage(editing ? '服务器已保存' : '服务器已新增');
      await loadAll();
    } catch (err) {
      setMessage(err.message);
    }
  }

  async function syncSelected() {
    if (!selected) return;
    setMessage('同步任务已触发');
    const result = await client.sync(selected.id);
    setMessage(result.status === 'success' ? '同步完成' : `同步失败：${result.error_message}`);
    await loadAll();
    await loadDetails(selected.id);
  }

  async function saveServiceNote(row, note) {
    if (!selected) return;
    setSnapshot((current) => ({
      ...current,
      inventory: (current?.inventory || []).map((item) => (
        item.service_key === row.service_key ? { ...item, note } : item
      )),
    }));
    await client.saveServiceNote(selected.id, row.service_key, note);
  }

  async function copyService(row) {
    if (!selected) return;
    const ok = window.confirm(`复制 ${row.service} 到本机归档目录？不会自动启动或覆盖本机服务。`);
    if (!ok) return;
    setCopyingKey(row.service_key);
    setMessage(`正在复制 ${row.service}...`);
    try {
      const job = await client.copyService(selected.id, row.service_key);
      setCopyJobs((current) => [job, ...current.filter((item) => item.job_id !== job.job_id)]);
      setMessage(`已开始复制：${row.service}`);
    } catch (err) {
      setMessage(`复制失败：${err.message}`);
    } finally {
      setCopyingKey('');
    }
  }

  async function importSamples() {
    const result = await client.importSamples();
    setMessage(`已导入 ${result.imported} 台示例服务器`);
    await loadAll();
  }

  async function removeSelected() {
    if (!selected) return;
    await client.deleteServer(selected.id);
    setSelectedId(null);
    setSnapshot(null);
    await loadAll();
  }

  async function manageLocalService(item, action) {
    const actionText = { install: '安装', start: '启动', stop: '停止', delete: '删除' }[action];
    const destructive = action === 'delete';
    if (destructive && !window.confirm(`删除本机复制服务 ${item.service}？会停止服务、移除 copied systemd unit，并删除复制目录。`)) return;
    setLocalBusy(`${item.copy_id}:${action}`);
    setMessage(`${actionText} ${item.service}...`);
    try {
      if (action === 'install') await client.installLocalService(item.copy_id);
      if (action === 'start') await client.startLocalService(item.copy_id);
      if (action === 'stop') await client.stopLocalService(item.copy_id);
      if (action === 'delete') await client.deleteLocalService(item.copy_id);
      setMessage(`${item.service} 已${actionText}`);
      const [copied, jobs] = await Promise.all([client.localServices(), client.copyJobs()]);
      setLocalServices(copied);
      setCopyJobs(jobs);
      await loadAll();
    } catch (err) {
      setMessage(`${actionText}失败：${err.message}`);
    } finally {
      setLocalBusy('');
    }
  }

  if (!session) return <Login onLogin={setLoggedIn} notice={authNotice} />;

  const stats = {
    servers: servers.length,
    online: servers.filter((server) => server.last_status === 'online').length,
    services: snapshot?.inventory?.length || snapshot?.services?.length || 0,
    ports: snapshot?.ports?.length || 0,
  };

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <div className="brand"><Server size={22} /><span>Service Management</span></div>
        <button className="secondary-btn wide" onClick={() => setEditing(false)}><Plus size={16} />新增服务器</button>
        <button className="ghost-btn wide" onClick={importSamples}><Database size={16} />导入示例</button>
        <div className="server-list">
          {servers.map((server) => (
            <button key={server.id} className={`server-row ${selected?.id === server.id ? 'active' : ''}`} onClick={() => setSelectedId(server.id)}>
              <span className={`status-dot ${server.last_status}`} />
              <span>
                <strong>{server.name}</strong>
                <small>{server.username}@{server.host}:{server.port}</small>
              </span>
            </button>
          ))}
        </div>
      </aside>
      <section className="workspace">
        <header className="topbar">
          <div>
            <p className="eyebrow">只读服务清单</p>
            <h1>{selected ? selected.name : '新增服务器'}</h1>
          </div>
          <div className="toolbar">
            <button className="ghost-btn" onClick={() => setEditing(true)} disabled={!selected}>编辑</button>
            <button className="ghost-btn danger" onClick={removeSelected} disabled={!selected}><Trash2 size={16} /></button>
            <button className="primary-btn" onClick={syncSelected} disabled={!selected}><RefreshCw size={16} />同步</button>
          </div>
        </header>
        {message && <div className="toast">{message}</div>}

        <div className="stats-grid">
          <Stat icon={Server} label="服务器" value={stats.servers} />
          <Stat icon={Activity} label="在线" value={stats.online} />
          <Stat icon={Terminal} label="服务" value={stats.services} />
          <Stat icon={ListRestart} label="端口" value={stats.ports} />
        </div>

        <div className="content-grid">
          <section className="surface">
            <div className="section-head">
              <h2>{editing ? '编辑服务器' : '服务器配置'}</h2>
            </div>
            <ServerForm active={editing ? selected : null} onSubmit={saveServer} />
          </section>

          <section className="surface">
            <div className="section-head">
              <h2>凭证</h2>
              {selected?.has_credentials && <span className="pill">已配置</span>}
            </div>
            {selected ? <CredentialForm server={selected} onSave={client.saveCredentials} /> : <p className="muted">先新增服务器。</p>}
          </section>
        </div>

        <section className="surface">
          <div className="section-head">
            <h2>服务清单</h2>
            <label className="search"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="筛选服务" /></label>
          </div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>服务</th><th>端口</th><th>用途</th><th>地址</th><th>状态</th><th>备注</th><th>操作</th></tr></thead>
              <tbody>
                {filteredInventory.map((item, index) => (
                  <tr key={`${item.service_key}-${index}`}>
                    <td><strong>{item.service}</strong><small className="subtle">{item.unit}</small></td>
                    <td className="port-cell">{item.port || '-'}</td>
                    <td>{item.purpose || '-'}</td>
                    <td><AddressLinks value={item.address} /></td>
                    <td className="status-cell"><span className={`status-pill ${item.status}`}>{item.status || '-'}</span></td>
                    <td>
                      <input
                        className="note-input"
                        defaultValue={item.note || ''}
                        placeholder="添加备注"
                        onBlur={(event) => saveServiceNote(item, event.target.value)}
                      />
                    </td>
                    <td>
                      <button className="icon-action" onClick={() => copyService(item)} disabled={copyingKey === item.service_key} title="复制到本机归档目录">
                        <Copy size={15} />{copyingKey === item.service_key ? '复制中' : '复制'}
                      </button>
                    </td>
                  </tr>
                ))}
                {!filteredInventory.length && <tr><td colSpan="7" className="empty">暂无服务清单</td></tr>}
              </tbody>
            </table>
          </div>
        </section>

        <section className="surface">
          <div className="section-head">
            <h2>本机已复制服务</h2>
            <button className="ghost-btn" onClick={loadAll}><RefreshCw size={16} />刷新</button>
          </div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>服务</th><th>来源</th><th>状态</th><th>复制目录</th><th>操作</th></tr></thead>
              <tbody>
                {visibleCopyJobs.map((job) => (
                  <tr key={job.job_id}>
                    <td><strong>{job.service}</strong><small className="subtle">复制任务 {job.job_id.slice(0, 8)}</small></td>
                    <td>{job.source_server || '-'}<small className="subtle">{job.source_host}</small></td>
                    <td>
                      <div className="progress-cell">
                        <span className={`status-pill ${job.status === 'failed' ? '' : 'active'}`}>{job.status === 'failed' ? '失败' : '复制中'}</span>
                        <div className="progress-track"><span style={{ width: `${job.percent || 1}%` }} /></div>
                        <small className="subtle">{job.message || job.stage}</small>
                      </div>
                    </td>
                    <td><small className="subtle">{job.target_dir || '复制完成后显示目录'}</small></td>
                    <td><span className="muted">等待完成</span></td>
                  </tr>
                ))}
                {localServices.map((item) => (
                  <tr key={item.copy_id}>
                    <td><strong>{item.service}</strong><small className="subtle">{item.unit_name}</small></td>
                    <td>{item.source_server || '-'}<small className="subtle">{item.source_host}</small></td>
                    <td><span className={`status-pill ${item.status === 'active' ? 'active' : ''}`}>{item.installed ? item.status : '未安装'}</span></td>
                    <td><small className="subtle">{item.target_dir}</small></td>
                    <td>
                      <div className="action-row">
                        <button className="icon-action" onClick={() => manageLocalService(item, 'install')} disabled={localBusy || item.installed}>
                          <Plus size={15} />安装
                        </button>
                        <button className="icon-action" onClick={() => manageLocalService(item, 'start')} disabled={localBusy || !item.installed || item.status === 'active'}>
                          <Play size={15} />启动
                        </button>
                        <button className="icon-action" onClick={() => manageLocalService(item, 'stop')} disabled={localBusy || !item.installed || item.status !== 'active'}>
                          <Square size={15} />停止
                        </button>
                        <button className="icon-action danger" onClick={() => manageLocalService(item, 'delete')} disabled={localBusy}>
                          <Trash2 size={15} />删除
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
                {!localServices.length && !visibleCopyJobs.length && <tr><td colSpan="5" className="empty">还没有复制到本机的服务</td></tr>}
              </tbody>
            </table>
          </div>
        </section>


        <div className="content-grid">
          <section className="surface">
            <div className="section-head"><h2>同步历史</h2></div>
            <Timeline items={runs} />
          </section>
          <section className="surface">
            <div className="section-head"><h2>审计日志</h2></div>
            <Timeline items={audit} audit />
          </section>
        </div>
      </section>
    </main>
  );
}

function Stat({ icon: Icon, label, value }) {
  return <div className="stat"><Icon size={18} /><span>{label}</span><strong>{value}</strong></div>;
}

function AddressLinks({ value }) {
  const links = String(value || '')
    .split(',')
    .map((item) => item.trim())
    .filter((item) => item && item !== '-' && /^https?:\/\//i.test(item));

  if (!links.length) return <span>-</span>;

  return (
    <div className="address-links">
      {links.map((link) => (
        <a key={link} href={link} target="_blank" rel="noreferrer">
          {link}
        </a>
      ))}
    </div>
  );
}

function Timeline({ items, audit = false }) {
  if (!items?.length) return <p className="empty">暂无记录</p>;
  return (
    <div className="timeline">
      {items.slice(0, 8).map((item) => (
        <div className="timeline-item" key={item.id}>
          <Clock size={15} />
          <span>
            <strong>{audit ? item.action : item.status}</strong>
            <small>{audit ? item.created_at : item.started_at}{item.error_message ? ` ? ${item.error_message}` : ''}</small>
          </span>
        </div>
      ))}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<Dashboard />);
