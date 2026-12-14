const groups = ['overview', 'activity', 'hardware', 'services', 'processes', 'smart', 'docker'];
const heavyGroups = new Set(['hardware', 'processes', 'smart', 'docker']);
const states = new Map(groups.map(group => [group, {
  items: new Map(), pending: null, lastStart: -Infinity, error: null, loaded: false, limited: true,
}]));
const sections = [
  ['sistema', 'Sistema y hardware', ['overview', 'hardware'], /^(system|processor)$/],
  ['cpu-ram', 'CPU y memoria', ['overview', 'activity'], /^(cpu|memory|swap)$/],
  ['temperaturas', 'Temperaturas y ventiladores', ['overview'], /^(thermal:|fan:|temperatures)/],
  ['almacenamiento', 'Almacenamiento y SMART', ['overview', 'activity', 'hardware', 'smart'], /^(mount|disk|io:|smart)/],
  ['red', 'Red', ['activity'], /^net:/],
  ['energia', 'Batería y alimentación', ['hardware'], /^(power|battery)/],
  ['servicios', 'Servicios y Docker', ['services', 'docker'], /^(service:|docker|container:)/],
  ['procesos', 'Procesos', ['processes'], /^proc/],
];

const $ = id => document.getElementById(id);
const automatic = $('automatic');
const interval = $('interval');
const refresh = $('refresh');
const number = new Intl.NumberFormat('es-CO', {maximumFractionDigits: 1});
const clock = new Intl.DateTimeFormat('es-CO', {hour: '2-digit', minute: '2-digit', second: '2-digit'});
const fullTime = new Intl.DateTimeFormat('es-CO', {dateStyle: 'short', timeStyle: 'medium'});
let timer;
let closed = false;
let lastUpdate;
let manualBatch;
let activeMode;

function element(tag, name, content) {
  const node = document.createElement(tag);
  if (name) node.className = name;
  if (content !== undefined) node.textContent = content;
  return node;
}

function format(value, unit) {
  if (value === null || value === undefined) return 'Sin dato';
  if (typeof value === 'boolean') return value ? 'Sí' : 'No';
  if (unit === 'datetime') return fullTime.format(new Date(value));
  if (unit === 's') {
    const days = Math.floor(value / 86400);
    const hours = Math.floor(value / 3600) % 24;
    const minutes = Math.floor(value / 60) % 60;
    return [days && `${days} d`, (days || hours) && `${hours} h`,
      (!days && (hours || minutes)) && `${minutes} min`].filter(Boolean).join(' ') || `${value} s`;
  }
  if (unit === 'B' || unit === 'B/s') {
    const names = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
    let magnitude = 0;
    while (value >= 1024 && magnitude < names.length - 1) {
      value /= 1024;
      magnitude++;
    }
    return `${number.format(value)} ${names[magnitude]}${unit.endsWith('/s') ? '/s' : ''}`;
  }
  return `${typeof value === 'number' ? number.format(value) : value}${unit ? ` ${unit}` : ''}`;
}

function metric(entry, key) {
  return entry?.item.metrics.find(field => field.key === key);
}

function labelFor(entry) {
  if (entry.stale) return 'Desactualizada';
  return {normal: 'Disponible', unavailable: 'No disponible', unknown: 'Sin determinar',
    critical: 'Crítico', warning: 'Advertencia'}[entry.item.availability] ?? 'Sin determinar';
}

function groupItems(group) {
  return [...states.get(group).items.values()];
}

function setMode(mode) {
  activeMode = mode;
  $('mode').hidden = activeMode !== 'demo';
}

function markStale(entry, reason) {
  return {...entry, stale: true, reason};
}

function receive(state, snapshot) {
  const next = new Map();
  for (const item of snapshot.components) {
    const previous = state.items.get(item.key);
    const findings = snapshot.findings.filter(finding => finding.component === item.key);
    if (previous && (previous.item.availability === 'normal' || previous.findings.length)) {
      const recoveredMetrics = item.metrics.filter(field => field.value !== null);
      const knownFields = new Set(recoveredMetrics.map(field => field.key));
      if (item.availability !== 'normal' && !recoveredMetrics.length) {
        next.set(item.key, markStale(previous, item.reason ?? 'Lectura no disponible'));
        continue;
      }
      for (const finding of previous.findings) {
        if (finding.evidence.some(key => !knownFields.has(key)) &&
            !findings.some(current => current.message === finding.message && current.status === finding.status)) {
          findings.push({...finding, staleAt: finding.staleAt ?? previous.time});
        }
      }
    }
    next.set(item.key, {item, findings, time: snapshot.captured_at, stale: false});
  }
  const failed = snapshot.components.length > 0 &&
    snapshot.components.every(item => item.availability !== 'normal');
  for (const [key, previous] of state.items) {
    if (!next.has(key) && (failed || previous.findings.length)) {
      next.set(key, markStale(previous, failed ? 'Grupo sin lectura válida' : 'Componente sin lectura nueva'));
    }
  }
  if (snapshot.components.some(item => item.availability === 'normal')) {
    const capture = new Date(snapshot.captured_at);
    if (!lastUpdate || capture > lastUpdate) lastUpdate = capture;
  }
  state.items = next;
  state.error = null;
  state.loaded = true;
  state.limited = snapshot.limited;
  setMode(snapshot.mode);
}

function fail(state, reason) {
  state.items = new Map([...state.items].map(([key, entry]) => [key, markStale(entry, reason)]));
  state.error = reason;
  state.loaded = true;
}

function load(group) {
  const state = states.get(group);
  if (state.pending) return state.pending;
  state.lastStart = performance.now();
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 14000);
  state.pending = fetch(`/api/${group}`, {signal: controller.signal, cache: 'no-store'})
    .then(response => {
      if (!response.ok) throw Error('HTTP');
      return response.json();
    })
    .then(snapshot => receive(state, snapshot))
    .catch(() => {
      if (!closed) fail(state, 'No se pudo actualizar el grupo');
    })
    .finally(() => {
      clearTimeout(timeout);
      state.pending = null;
      state.controller = null;
      if (!closed) {
        render();
        schedule();
      }
    });
  state.controller = controller;
  return state.pending;
}

function elapsedLimit(group) {
  return (heavyGroups.has(group) ? 60 : Number(interval.value)) * 1000;
}

function schedule() {
  clearTimeout(timer);
  if (closed || document.hidden || !automatic.checked) return;
  const idle = groups.filter(group => !states.get(group).pending);
  if (!idle.length) return;
  const now = performance.now();
  const delay = Math.min(...idle.map(group => states.get(group).lastStart + elapsedLimit(group) - now));
  timer = setTimeout(() => {
    if (closed || document.hidden || !automatic.checked) return;
    const current = performance.now();
    for (const group of idle) {
      if (!states.get(group).pending && current - states.get(group).lastStart >= elapsedLimit(group)) {
        load(group);
      }
    }
    schedule();
  }, Math.max(20, delay));
}

function updateAll() {
  if (manualBatch) return manualBatch;
  refresh.setAttribute('aria-busy', 'true');
  manualBatch = Promise.allSettled(groups.map(load)).finally(() => {
    manualBatch = null;
    refresh.setAttribute('aria-busy', 'false');
  });
  return manualBatch;
}

function card(title, icon, entry, key, description, loadingGroup, fallback) {
  const node = element('article', 'card');
  const head = element('div', 'card-head');
  const glyph = element('span', 'card-icon', icon);
  glyph.setAttribute('aria-hidden', 'true');
  head.append(glyph, element('span', null, title));
  node.append(head);
  const field = metric(entry, key);
  const severity = entry?.findings.some(f => f.status === 'critical') ? 'critical'
    : entry?.findings.length ? 'warning' : '';
  if (severity) node.classList.add(severity);
  const rendered = field?.value !== null && field?.value !== undefined
    ? format(field.value, field.unit) : fallback ?? (states.get(loadingGroup).loaded ? 'Sin dato' : '…');
  node.append(element('strong', null, rendered));
  if (field?.unit === '%' && typeof field.value === 'number') {
    const bar = element('progress');
    bar.max = 100;
    bar.value = field.value;
    bar.setAttribute('aria-label', title);
    node.append(bar);
  }
  const caption = entry?.stale
    ? `Desactualizada · ${fullTime.format(new Date(entry.time))}`
    : entry?.reason || entry?.item.reason || description;
  if (caption) node.append(element('p', null, caption));
  return node;
}

function renderAttention(entries) {
  const all = entries.flatMap(entry => entry.findings.map(finding => ({entry, finding})));
  all.sort((a, b) => Number(b.finding.status === 'critical') - Number(a.finding.status === 'critical'));
  const incomplete = [...states.values()].some(s => !s.loaded || s.error || s.limited) ||
    entries.some(entry => entry.stale || entry.item.availability !== 'normal' ||
      entry.findings.some(finding => finding.staleAt));
  const severity = all[0]?.finding.status ?? (incomplete ? 'unknown' : 'normal');
  $('health').className = `badge ${severity}`;
  $('health').textContent = {normal: 'Normal', unknown: 'Evaluación parcial', critical: 'Crítico',
    warning: 'Advertencia'}[severity];
  const panel = $('attention');
  panel.className = `attention ${severity}`;
  const title = element('h2', null, all.length ? 'Requiere atención'
    : entries.length ? 'Estado de las comprobaciones' : 'Consultando el servidor');
  title.id = 'attention-title';
  const children = [title];
  if (all.length) {
    const list = element('ul');
    for (const {entry, finding} of all) {
      const staleAt = finding.staleAt ?? (entry.stale ? entry.time : null);
      const suffix = staleAt ? ` · Desactualizada desde ${fullTime.format(new Date(staleAt))}` : '';
      list.append(element('li', null, `${finding.message}${suffix}`));
    }
    children.push(list);
  }
  if (incomplete) children.push(element('p', null, 'Evaluación parcial. Algunas lecturas están pendientes o no están disponibles.'));
  else if (!all.length) children.push(element('p', null, 'Sin advertencias en las lecturas disponibles.'));
  panel.replaceChildren(...children);
}

function renderComponent(entry) {
  const node = element('article', 'component');
  node.append(element('h3', null, entry.item.title));
  const status = entry.stale ? 'stale' : entry.item.availability;
  node.append(element('span', `badge ${status}`, labelFor(entry)));
  node.append(element('p', null, `${entry.item.source} · ${fullTime.format(new Date(entry.time))}`));
  if (entry.reason || entry.item.reason) node.append(element('p', null, entry.reason || entry.item.reason));
  const values = element('dl');
  for (const field of entry.item.metrics) {
    const row = element('div');
    row.append(element('dt', null, field.label), element('dd', null, format(field.value, field.unit)));
    values.append(row);
  }
  if (values.children.length) node.append(values);
  return node;
}

const panels = sections.map(([id, title, names, accepts]) => {
  const node = element('details', 'panel');
  node.id = id;
  const body = element('div', 'panel-body');
  node.append(element('summary', null, title), body);
  $('detail-panels').append(node);
  return {node, body, names, accepts};
});

function render() {
  const entries = groups.flatMap(groupItems);
  const select = key => entries.find(entry => entry.item.key === key);
  const system = select('system');
  const name = metric(system, 'host')?.value ?? 'Servidor local';
  $('host').textContent = name;
  $('sidebar-host').textContent = name;
  $('updated').textContent = lastUpdate ? `Última lectura · ${clock.format(lastUpdate)}` : 'Esperando lecturas';
  renderAttention(entries);
  const ram = select('memory');
  const temp = entries.find(entry => entry.item.key.startsWith('thermal:') && metric(entry, 'component')?.value === 'CPU');
  const storage = select('mount:/') ?? entries.find(entry => entry.item.key.startsWith('mount:'));
  const disks = groupItems('smart');
  const smart = disks.find(e => e.findings.some(f => f.status === 'critical'))
    ?? disks.find(e => e.findings.length)
    ?? disks.find(e => e.item.availability !== 'normal') ?? disks[0];
  const smartValue = smart?.findings.some(f => f.status === 'critical') ? 'Crítico'
    : smart?.findings.length ? 'Advertencia' : smart ? (smart.item.availability === 'normal'
    ? 'Sin alertas' : labelFor(smart)) : undefined;
  $('cards').replaceChildren(
    card('Uso de CPU', '⌁', select('cpu'), 'usage', 'Última muestra', 'activity'),
    card('Memoria RAM', '▤', ram, 'usage', ram ? `${format(metric(ram, 'available')?.value, 'B')} disponibles` : '', 'overview'),
    card('Temperatura CPU', '◈', temp, 'temperature', temp?.item.title, 'overview'),
    card('Capacidad de almacenamiento', '◉', storage, 'usage',
      storage ? `${format(metric(storage, 'free')?.value, 'B')} disponibles · ${storage.item.title}` : '', 'overview'),
    card('Tiempo activo', '◷', system, 'uptime', 'Desde el último arranque', 'overview'),
    card('Salud de almacenamiento', '◇', smart, '', 'Evaluación SMART', 'smart', smartValue),
  );
  for (const {body, names, accepts} of panels) {
    const selected = names.flatMap(groupItems).filter(entry => accepts.test(entry.item.key));
    const errors = names.map(name => states.get(name).error).filter(Boolean);
    if (!selected.length) {
      const pending = names.some(name => !states.get(name).loaded);
      body.replaceChildren(element('p', null, pending ? 'Consultando…' : errors[0] ?? 'Sin datos disponibles'));
    } else {
      body.replaceChildren(...selected.map(renderComponent));
    }
  }
}

refresh.addEventListener('click', updateAll);
automatic.addEventListener('change', schedule);
interval.addEventListener('change', schedule);
document.addEventListener('visibilitychange', schedule);
window.addEventListener('pagehide', () => {
  closed = true;
  clearTimeout(timer);
  for (const state of states.values()) state.controller?.abort();
});
window.addEventListener('pageshow', event => {
  if (event.persisted) {
    closed = false;
    schedule();
  }
});
for (const link of document.querySelectorAll('nav a')) {
  link.addEventListener('click', () => {
    for (const other of document.querySelectorAll('nav a')) other.removeAttribute('aria-current');
    link.setAttribute('aria-current', 'location');
    const target = document.querySelector(link.hash);
    if (target instanceof HTMLDetailsElement) target.open = true;
  });
}
document.querySelector('nav a').setAttribute('aria-current', 'location');
render();
updateAll();
