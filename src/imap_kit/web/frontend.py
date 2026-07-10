"""Встроенный GUI-lite (одностраничный) для локального web-сервера imap-kit.

HTML держим строкой, чтобы не тащить data-файлы в пакет. Токен фронт берёт из
?token= в URL и шлёт в заголовке X-Token.
"""

from __future__ import annotations

FRONTEND_HTML = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>imap-kit</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: system-ui, sans-serif; max-width: 900px; margin: 1.5rem auto;
         padding: 0 1rem; line-height: 1.4; }
  h1 { font-size: 1.4rem; } h2 { font-size: 1.05rem; margin-top: 1.5rem; }
  fieldset { border: 1px solid #8884; border-radius: 8px; margin: 0 0 1rem; }
  label { display: inline-block; min-width: 7rem; }
  input, select { padding: .3rem; margin: .2rem 0; }
  input[type=text], input[type=password] { width: 16rem; }
  button { padding: .4rem .8rem; margin: .2rem .3rem .2rem 0; cursor: pointer; }
  .danger { color: #b00; }
  pre { background: #8881; padding: .8rem; border-radius: 8px; overflow-x: auto; }
  table { border-collapse: collapse; width: 100%; font-size: .85rem; }
  th, td { border-bottom: 1px solid #8883; padding: .3rem; text-align: left; }
  .muted { opacity: .7; font-size: .85rem; }
</style>
</head>
<body>
<h1>imap-kit</h1>
<p class="muted">Локальный GUI-lite (loopback). Пароль остаётся в этом процессе.</p>

<fieldset>
  <legend>Подключение</legend>
  <div><label>Host</label><input id="host" type="text" placeholder="imap.example.com"></div>
  <div><label>User</label><input id="user" type="text" placeholder="me@example.com"></div>
  <div><label>Password</label><input id="password" type="password"></div>
  <div><label>Port</label><input id="port" type="number" value="993" style="width:6rem">
       <label style="min-width:3rem">SSL</label><input id="ssl" type="checkbox" checked></div>
</fieldset>

<h2>Только чтение</h2>
<button onclick="run('/api/size', base())">Размер ящика</button>
<button onclick="run('/api/audit', {...base(), folder: prompt('Папка','Archive')})">Аудит папки</button>
<button onclick="run('/api/backup', {...base(), out: prompt('Каталог бэкапа','backup'), folder: prompt('Папка (пусто = все)','')||null})">Бэкап</button>

<h2>Чистка (двухфазная)</h2>
<div><label>Папка</label><input id="cfolder" type="text" value="Archive"></div>
<div><label>Старше лет</label><input id="cyears" type="number" value="2" style="width:6rem">
     <label style="min-width:9rem">Только со вложениями</label><input id="catt" type="checkbox" checked></div>
<button onclick="doPlan()">1. Построить план</button>
<div id="planbox"></div>

<h2>Результат</h2>
<pre id="out">—</pre>

<script>
const token = new URLSearchParams(location.search).get('token') || '';
let lastPlan = null;

function base() {
  return {
    host: document.getElementById('host').value.trim(),
    user: document.getElementById('user').value.trim(),
    password: document.getElementById('password').value,
    port: parseInt(document.getElementById('port').value || '993', 10),
    ssl: document.getElementById('ssl').checked,
  };
}
function show(x) { document.getElementById('out').textContent =
  typeof x === 'string' ? x : JSON.stringify(x, null, 2); }

async function api(path, body) {
  const r = await fetch(path, {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Token': token},
    body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((data && data.detail) || ('HTTP ' + r.status));
  return data;
}
async function run(path, body) {
  show('...');
  try { show(await api(path, body)); } catch (e) { show('Ошибка: ' + e.message); }
}

async function doPlan() {
  const body = {
    ...base(),
    folder: document.getElementById('cfolder').value.trim(),
    with_attachments: document.getElementById('catt').checked,
    older_than_years: parseInt(document.getElementById('cyears').value || '0', 10) || null,
  };
  document.getElementById('planbox').innerHTML = 'Строю план...';
  try {
    const plan = await api('/api/cleanup/plan', body);
    lastPlan = plan;
    renderPlan(plan);
  } catch (e) {
    document.getElementById('planbox').innerHTML = '';
    show('Ошибка: ' + e.message);
  }
}

function renderPlan(plan) {
  const rows = plan.candidates.slice(0, 200).map(c =>
    `<tr><td>${c.date}</td><td>${esc(c.sender)}</td><td>${esc(c.subject)}</td>` +
    `<td>${c.size_human}</td></tr>`).join('');
  document.getElementById('planbox').innerHTML =
    `<p><b>${plan.candidates.length}</b> кандидатов, суммарно ` +
    `${(plan.total_size/1048576).toFixed(1)} MB. Показаны первые 200.</p>` +
    `<table><tr><th>Дата</th><th>От</th><th>Тема</th><th>Размер</th></tr>${rows}</table>` +
    `<p class="danger">Удаление необратимо. Введите DELETE и нажмите «Применить».</p>` +
    `<input id="confirm" type="text" placeholder="DELETE">` +
    `<input id="maxdel" type="number" placeholder="max-delete" style="width:9rem">` +
    `<button onclick="doApply()">2. Применить</button>`;
}

async function doApply() {
  if (!lastPlan) return;
  const body = {
    ...base(),
    folder: lastPlan.folder,
    uidvalidity: lastPlan.uidvalidity,
    uids: lastPlan.candidates.map(c => c.uid),
    confirm: document.getElementById('confirm').value,
    max_delete: parseInt(document.getElementById('maxdel').value || '0', 10) || null,
  };
  await run('/api/cleanup/apply', body);
}

function esc(s) { const d = document.createElement('div'); d.textContent = s || ''; return d.innerHTML; }
</script>
</body>
</html>
"""
