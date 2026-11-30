const MACHINE_NAME = document.body.dataset.machine || 'Desktop';
const APP_VERSION = document.body.dataset.version || '';
const AUTO_CLOSE = document.body.dataset.autoclose === '1';

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').then((r) => r.update().catch(() => {})).catch(() => {});
}
const dropEndpoint = location.origin + '/drop';
document.getElementById('dropUrl').textContent = dropEndpoint;
const statusEl = document.getElementById('status');
const connDot = document.getElementById('connDot');
const targetBtn = document.getElementById('targetBtn');
const machineMenu = document.getElementById('machineMenu');
const machineList = document.getElementById('machineList');
const machineSummary = document.getElementById('machineSummary');
const receiptEl = document.getElementById('receipt');
const receiptTag = document.getElementById('receiptTag');
const receiptText = document.getElementById('receiptText');
const receiptTime = document.getElementById('receiptTime');
const textTileBtn = document.getElementById('textTileBtn');
const textForm = document.getElementById('textForm');
const textInput = document.getElementById('textInput');
const pulledCard = document.getElementById('pulledCard');
const pulledTextEl = document.getElementById('pulledText');
const pulledImgEl = document.getElementById('pulledImg');
const copyPulledBtn = document.getElementById('copyPulledBtn');
const savePulledBtn = document.getElementById('savePulledBtn');

let pulledState = { kind: '', text: '', blob: null, url: '' };
let lastAutoSentText = '';
let lastAutoSentImg = '';

function showStatus(msg, ok = true) {
  statusEl.textContent = '';
  const div = document.createElement('div');
  div.className = 'toast ' + (ok ? 'ok' : 'err');
  div.textContent = msg;
  statusEl.appendChild(div);
}

function showReceipt(kind, summary, isPull = false) {
  receiptTag.textContent = kind;
  receiptTag.className = 'receipt-tag' + (isPull ? ' pull' : '');
  receiptText.textContent = summary;
  receiptTime.textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  receiptEl.classList.add('show');
}

function setComposerOpen(open) {
  textForm.classList.toggle('open', open);
  textTileBtn.classList.toggle('active', open);
  textTileBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  if (open) {
    setTimeout(() => textInput.focus(), 20);
  }
}

textTileBtn.addEventListener('click', () => setComposerOpen(!textForm.classList.contains('open')));
document.getElementById('closeComposerBtn').addEventListener('click', () => setComposerOpen(false));

function clearPulled() {
  if (pulledState.url) URL.revokeObjectURL(pulledState.url);
  pulledState = { kind: '', text: '', blob: null, url: '' };
  pulledCard.classList.remove('show');
  pulledTextEl.style.display = 'none';
  pulledImgEl.style.display = 'none';
  savePulledBtn.style.display = 'none';
}

document.getElementById('closePulledBtn').addEventListener('click', clearPulled);

function renderMachines(machines) {
  machineList.textContent = '';
  const onlineCount = machines.filter((m) => m.online).length;
  machineSummary.textContent = onlineCount + '/' + machines.length + ' online';
  for (const m of machines) {
    const el = document.createElement(m.current ? 'div' : 'a');
    el.className = 'machine-item';
    if (!m.current && m.url) {
      el.href = m.url;
    }
    const left = document.createElement('div');
    left.className = 'machine-item-left';
    const dot = document.createElement('span');
    dot.className = 'dot ' + (m.online ? 'online' : 'offline');
    const names = document.createElement('div');
    names.className = 'machine-item-names';
    const s = document.createElement('span');
    s.className = 'machine-item-short';
    s.textContent = m.machine_name;
    const sub = document.createElement('span');
    sub.className = 'machine-item-sub';
    sub.textContent = (m.url || '').replace(/^https?:\/\//, '');
    names.appendChild(s);
    names.appendChild(sub);
    left.appendChild(dot);
    left.appendChild(names);
    const badge = document.createElement('span');
    badge.className = 'machine-badge' + (m.current ? ' current' : '');
    badge.textContent = m.current ? 'Current' : (m.online ? 'Switch' : 'Offline');
    el.appendChild(left);
    el.appendChild(badge);
    machineList.appendChild(el);
  }
}

async function loadPeers() {
  machineSummary.textContent = 'Checking...';
  try {
    const res = await fetch('/peers?t=' + Date.now(), { cache: 'no-store' });
    const data = await res.json();
    if (data && Array.isArray(data.machines)) {
      renderMachines(data.machines);
    }
  } catch {
    machineSummary.textContent = 'Unavailable';
  }
}

function setMenuOpen(open) {
  machineMenu.classList.toggle('open', open);
  targetBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  if (open) loadPeers();
}

targetBtn.addEventListener('click', (e) => {
  e.stopPropagation();
  setMenuOpen(!machineMenu.classList.contains('open'));
});

document.addEventListener('click', (e) => {
  if (machineMenu.classList.contains('open') && !machineMenu.contains(e.target) && !targetBtn.contains(e.target)) {
    setMenuOpen(false);
  }
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (machineMenu.classList.contains('open')) setMenuOpen(false);
    if (textForm.classList.contains('open')) setComposerOpen(false);
  }
});

async function checkHealth() {
  try {
    const res = await fetch('/healthz?t=' + Date.now(), { cache: 'no-store' });
    connDot.className = 'dot ' + (res.ok ? 'online' : 'offline');
  } catch {
    connDot.className = 'dot offline';
  }
}

checkHealth();

document.getElementById('copyUrlBtn').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(dropEndpoint);
    showStatus('Copied endpoint URL');
  } catch (err) {
    showStatus('Copy failed: ' + err.message, false);
  }
});

document.getElementById('updateBtn').addEventListener('click', async () => {
  showStatus('Checking for update...');
  try {
    if ('serviceWorker' in navigator) {
      const regs = await navigator.serviceWorker.getRegistrations();
      await Promise.all(regs.map((r) => r.update().catch(() => {})));
    }
    if (window.caches && caches.keys) {
      const keys = await caches.keys();
      await Promise.all(keys.map((k) => caches.delete(k)));
    }
    const res = await fetch('/healthz?t=' + Date.now(), { cache: 'no-store' });
    const data = await res.json();
    const ver = (data && data.version) ? data.version : APP_VERSION;
    location.replace('/?updated=' + encodeURIComponent(ver) + '&t=' + Date.now());
  } catch (err) {
    showStatus('Update failed: ' + err.message, false);
  }
});

const params = new URLSearchParams(location.search);
if (params.has('updated')) {
  showStatus('Updated to v' + (params.get('updated') || APP_VERSION));
  history.replaceState(null, '', '/');
}

async function parseJsonResponse(res) {
  const text = await res.text();
  try { return JSON.parse(text); } catch { return { ok: false, error: text || ('HTTP ' + res.status) }; }
}

async function sendBlob(blob, filename) {
  showStatus('Sending...');
  const fd = new FormData();
  fd.append('file', blob, filename || 'clipboard.png');
  const res = await fetch('/drop', { method: 'POST', body: fd });
  const data = await parseJsonResponse(res);
  if (!res.ok || !data.ok) throw new Error(data.error || 'Upload failed');
  const label = data.kind === 'file' ? 'Saved file on ' + MACHINE_NAME : 'Copied to ' + MACHINE_NAME + ' clipboard';
  showStatus(label);
  showReceipt(data.kind || 'image', filename || 'clipboard.png');
}

async function sendText(text) {
  showStatus('Sending...');
  const res = await fetch('/drop', {
    method: 'POST',
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
    body: text
  });
  const data = await parseJsonResponse(res);
  if (!res.ok || !data.ok) throw new Error(data.error || 'Send failed');
  showStatus('Copied text to ' + MACHINE_NAME + ' clipboard');
  showReceipt('text', text.replace(/\s+/g, ' ').slice(0, 80));
}

async function blobSignature(blob) {
  const head = new Uint8Array(await blob.slice(0, 64).arrayBuffer());
  return blob.size + ':' + blob.type + ':' + Array.from(head, (b) => b.toString(16).padStart(2, '0')).join('');
}

async function writePulledToPhoneClipboard() {
  if (pulledState.kind === 'text' && pulledState.text) {
    lastAutoSentText = pulledState.text;
    await navigator.clipboard.writeText(pulledState.text);
    return true;
  }
  if (pulledState.kind === 'image' && pulledState.blob && window.ClipboardItem && navigator.clipboard && navigator.clipboard.write) {
    lastAutoSentImg = await blobSignature(pulledState.blob);
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': pulledState.blob })]);
    return true;
  }
  return false;
}

copyPulledBtn.addEventListener('click', async () => {
  try {
    const ok = await writePulledToPhoneClipboard();
    showStatus(ok ? 'Copied to phone clipboard' : 'Tap Save to keep image', ok);
  } catch (err) {
    showStatus('Copy failed: ' + err.message, false);
  }
});

async function pullFromDesktop() {
  showStatus('Pulling from ' + MACHINE_NAME + '...');
  try {
    const res = await fetch('/clipboard?t=' + Date.now(), { cache: 'no-store' });
    if (!res.ok) {
      const data = await parseJsonResponse(res);
      throw new Error(data.error || ('HTTP ' + res.status));
    }
    const ct = (res.headers.get('Content-Type') || '').toLowerCase();
    clearPulled();
    if (ct.startsWith('image/')) {
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      pulledState = { kind: 'image', text: '', blob, url };
      lastAutoSentImg = await blobSignature(blob);
      pulledImgEl.src = url;
      pulledImgEl.style.display = 'block';
      savePulledBtn.href = url;
      savePulledBtn.style.display = 'inline-flex';
      pulledCard.classList.add('show');
      let copied = false;
      try { copied = await writePulledToPhoneClipboard(); } catch {}
      showStatus(copied ? 'Copied image from ' + MACHINE_NAME : 'Pulled image — tap Copy or Save');
      showReceipt('pull', 'image (' + Math.round(blob.size / 1024) + ' KB)', true);
      return;
    }
    const data = await parseJsonResponse(res);
    if (!data.ok) throw new Error(data.error || 'Pull failed');
    if (data.kind === 'text' && data.text) {
      pulledState = { kind: 'text', text: data.text, blob: null, url: '' };
      lastAutoSentText = data.text;
      pulledTextEl.textContent = data.text;
      pulledTextEl.style.display = 'block';
      pulledCard.classList.add('show');
      let copied = false;
      try { copied = await writePulledToPhoneClipboard(); } catch {}
      showStatus(copied ? 'Copied text from ' + MACHINE_NAME : 'Pulled text — tap Copy');
      showReceipt('pull', data.text.replace(/\s+/g, ' ').slice(0, 80), true);
      return;
    }
    showStatus(MACHINE_NAME + ' clipboard is empty', false);
  } catch (err) {
    showStatus('Pull failed: ' + err.message, false);
  }
}

document.getElementById('pullBtn').addEventListener('click', pullFromDesktop);

async function readAndSendClipboard(isAuto = false) {
  let attemptedSend = false;
  try {
    if (!navigator.clipboard) {
      if (!isAuto) showStatus('Clipboard API requires HTTPS or localhost', false);
      return false;
    }
    if (navigator.clipboard.read) {
      const items = await navigator.clipboard.read();
      for (const item of items) {
        const imgType = item.types.find((t) => t.startsWith('image/'));
        if (imgType) {
          const blob = await item.getType(imgType);
          const sig = await blobSignature(blob);
          if (isAuto && sig === lastAutoSentImg) return false;
          attemptedSend = true;
          await sendBlob(blob, 'clipboard.' + (imgType.split('/')[1] || 'png'));
          lastAutoSentImg = sig;
          return true;
        }
      }
    }
    const text = await navigator.clipboard.readText();
    if (text && text.trim()) {
      if (isAuto && text === lastAutoSentText) return false;
      attemptedSend = true;
      await sendText(text);
      lastAutoSentText = text;
      return true;
    }
    if (!isAuto) showStatus('Clipboard is empty', false);
  } catch (err) {
    if (attemptedSend) {
      showStatus('Send failed: ' + err.message, false);
    } else if (!isAuto) {
      showStatus('Clipboard access blocked: ' + err.message, false);
    }
  }
  return false;
}

document.getElementById('pasteBtn').addEventListener('click', () => readAndSendClipboard(false));

let dragDepth = 0;
window.addEventListener('dragenter', (e) => {
  e.preventDefault();
  dragDepth += 1;
  document.body.classList.add('dragging');
});
window.addEventListener('dragover', (e) => e.preventDefault());
window.addEventListener('dragleave', (e) => {
  e.preventDefault();
  dragDepth = Math.max(0, dragDepth - 1);
  if (dragDepth === 0) document.body.classList.remove('dragging');
});
window.addEventListener('drop', async (e) => {
  e.preventDefault();
  dragDepth = 0;
  document.body.classList.remove('dragging');
  const files = Array.from((e.dataTransfer && e.dataTransfer.files) || []);
  try {
    for (const f of files) await sendBlob(f, f.name);
  } catch (err) {
    showStatus(err.message, false);
  }
});

window.addEventListener('focus', () => { checkHealth(); readAndSendClipboard(true); });
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') { checkHealth(); readAndSendClipboard(true); }
});
if (!params.has('share_target') && !params.has('updated')) {
  setTimeout(() => readAndSendClipboard(true), 120);
}

document.getElementById('fileInput').addEventListener('change', async (e) => {
  const files = Array.from(e.target.files || []);
  if (!files.length) return;
  try {
    for (const f of files) await sendBlob(f, f.name);
    e.target.value = '';
  } catch (err) {
    showStatus(err.message, false);
  }
});

textInput.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    e.preventDefault();
    textForm.requestSubmit();
  }
});

textForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const val = textInput.value;
  if (!val.trim()) return;
  try {
    await sendText(val);
    textInput.value = '';
    setComposerOpen(false);
  } catch (err) {
    showStatus(err.message, false);
  }
});

document.addEventListener('paste', async (e) => {
  const items = Array.from((e.clipboardData || {}).items || []);
  for (const item of items) {
    if (item.type.startsWith('image/')) {
      e.preventDefault();
      try {
        await sendBlob(item.getAsFile(), 'pasted.png');
      } catch (err) {
        showStatus(err.message, false);
      }
      return;
    }
  }
});

if (AUTO_CLOSE) {
  setTimeout(() => {
    try { window.close(); } catch {}
    if (history.length > 1) { history.back(); }
  }, 450);
}
