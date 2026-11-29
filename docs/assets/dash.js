// Shared helpers for the commodity dashboards.
const PALETTE = ['#4caf7d', '#4c8daf', '#d9a441', '#c46b9c', '#8f7fd6', '#7fc4c4'];
const GRID = '#263229', TICK = '#8fa596';

const fmt = (v, d = 0) => v == null || isNaN(v) ? '–'
  : Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });

function pctChange(now, before) {
  if (now == null || before == null || before === 0) return null;
  return (now - before) / before * 100;
}
function pctHtml(p) {
  if (p == null) return '<span>–</span>';
  const cls = p > 0 ? 'up' : p < 0 ? 'down' : '';
  return `<span class="${cls}">${p > 0 ? '+' : ''}${p.toFixed(1)}%</span>`;
}

// Find the row closest to `days` before the last row (within ±21 days).
function rowDaysBefore(rows, days) {
  if (!rows.length) return null;
  const last = new Date(rows[rows.length - 1].date);
  const target = last.getTime() - days * 864e5;
  let best = null, bestGap = Infinity;
  for (const r of rows) {
    const gap = Math.abs(new Date(r.date).getTime() - target);
    if (gap < bestGap) { best = r; bestGap = gap; }
  }
  return bestGap <= 21 * 864e5 ? best : null;
}

// Range filter: '6M' | '1Y' | '3Y' | 'ALL'
function filterRange(rows, range) {
  if (range === 'ALL' || !rows.length) return rows;
  const months = { '6M': 6, '1Y': 12, '3Y': 36 }[range];
  const cut = new Date(rows[rows.length - 1].date);
  cut.setMonth(cut.getMonth() - months);
  const iso = cut.toISOString().slice(0, 10);
  return rows.filter(r => r.date >= iso);
}

function rangeButtons(el, initial, onChange) {
  let current = initial;
  const draw = () => {
    el.innerHTML = '';
    ['6M', '1Y', '3Y', 'ALL'].forEach(r => {
      const b = document.createElement('button');
      b.className = 'chip' + (r === current ? ' active' : '');
      b.textContent = r === 'ALL' ? 'All' : r;
      b.onclick = () => { current = r; draw(); onChange(r); };
      el.appendChild(b);
    });
  };
  draw();
}

function toggleChips(el, names, active, onChange) {
  const draw = () => {
    el.innerHTML = '';
    names.forEach(n => {
      const b = document.createElement('button');
      b.className = 'chip' + (active.has(n) ? ' active' : '');
      b.textContent = n;
      b.onclick = () => {
        if (active.has(n)) { if (active.size > 1) active.delete(n); } else active.add(n);
        draw(); onChange();
      };
      el.appendChild(b);
    });
  };
  draw();
}

function baseOptions(yTitle, extra = {}) {
  return {
    responsive: true, maintainAspectRatio: false, animation: false,
    interaction: { mode: 'index', intersect: false },
    elements: { point: { radius: 0, hoverRadius: 4 }, line: { borderWidth: 2, tension: 0 } },
    scales: {
      x: { ticks: { color: TICK, maxTicksLimit: 10, maxRotation: 0 }, grid: { color: GRID } },
      y: { ticks: { color: TICK, callback: v => fmt(v) }, grid: { color: GRID },
           title: { display: !!yTitle, text: yTitle, color: TICK } },
    },
    plugins: {
      legend: { labels: { color: '#e8efe9', boxWidth: 12 } },
      tooltip: { callbacks: { label: c => `${c.dataset.label}: ${fmt(c.parsed.y, 2)}` } },
    },
    ...extra,
  };
}

function drawChart(holder, canvasId, config) {
  if (holder[canvasId]) holder[canvasId].destroy();
  // Show dots when a series is sparse, so single points stay visible
  const n = (config.data.labels || []).length;
  if (config.type === 'line' && n < 40) config.options.elements.point.radius = 3;
  holder[canvasId] = new Chart(document.getElementById(canvasId), config);
}

async function loadJson(path) {
  const res = await fetch(path, { cache: 'no-store' });
  if (!res.ok) throw new Error(res.status);
  return res.json();
}
