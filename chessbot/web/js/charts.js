/** Tiny hand-written canvas charts (no chart library, no build step). */

const COLORS = {
  teal: "#37e0c8",
  tealSoft: "rgba(55, 224, 200, 0.18)",
  gold: "#c9a15c",
  goldSoft: "rgba(201, 161, 92, 0.18)",
  violet: "#8b7dff",
  text: "#c3cad8",
  dim: "#5d6678",
  line: "rgba(255,255,255,0.07)",
  bg: "#0b1019",
};

function prepare(canvas, cssHeight) {
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(120, Math.round(rect.width || canvas.parentElement?.clientWidth || 320));
  const height = Math.max(40, Math.round(cssHeight || rect.height || 120));
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  canvas.style.height = `${height}px`;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  return { ctx, width, height };
}

function roundRect(ctx, x, y, w, h, r) {
  const radius = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + w, y, x + w, y + h, radius);
  ctx.arcTo(x + w, y + h, x, y + h, radius);
  ctx.arcTo(x, y + h, x, y, radius);
  ctx.arcTo(x, y, x + w, y, radius);
  ctx.closePath();
}

/* -------------------------------------------------------------------------- */
/* Evaluation curve                                                           */
/* -------------------------------------------------------------------------- */
export function drawEvalChart(canvas, values, height = 96) {
  const stage = prepare(canvas, height);
  if (!stage) return;
  const { ctx, width, height: h } = stage;
  const data = values.length ? values : [0];
  const clamp = (value) => Math.max(-800, Math.min(800, value));
  const pad = 6;
  const mid = h / 2;

  ctx.strokeStyle = COLORS.line;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(0, mid);
  ctx.lineTo(width, mid);
  ctx.stroke();

  if (data.length === 1) {
    ctx.fillStyle = COLORS.text;
    ctx.font = "500 10px ui-monospace, monospace";
    ctx.fillText(`${(data[0] / 100).toFixed(2)}`, width - 34, mid - 6);
    return;
  }

  const x = (index) => pad + (index / (data.length - 1)) * (width - pad * 2);
  const y = (value) => mid - (clamp(value) / 800) * (mid - 10);

  ctx.beginPath();
  ctx.moveTo(x(0), mid);
  data.forEach((value, index) => ctx.lineTo(x(index), y(value)));
  ctx.lineTo(x(data.length - 1), mid);
  ctx.closePath();
  const gradient = ctx.createLinearGradient(0, 0, 0, h);
  gradient.addColorStop(0, "rgba(55, 224, 200, 0.30)");
  gradient.addColorStop(0.5, "rgba(55, 224, 200, 0.05)");
  gradient.addColorStop(1, "rgba(201, 161, 92, 0.14)");
  ctx.fillStyle = gradient;
  ctx.fill();

  ctx.beginPath();
  data.forEach((value, index) => {
    const px = x(index);
    const py = y(value);
    if (index === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  });
  ctx.strokeStyle = COLORS.teal;
  ctx.lineWidth = 1.6;
  ctx.lineJoin = "round";
  ctx.shadowColor = "rgba(55,224,200,0.55)";
  ctx.shadowBlur = 6;
  ctx.stroke();
  ctx.shadowBlur = 0;

  const lastX = x(data.length - 1);
  const lastY = y(data[data.length - 1]);
  ctx.beginPath();
  ctx.arc(lastX, lastY, 3, 0, Math.PI * 2);
  ctx.fillStyle = COLORS.teal;
  ctx.fill();
  ctx.beginPath();
  ctx.arc(lastX, lastY, 6, 0, Math.PI * 2);
  ctx.fillStyle = "rgba(55,224,200,0.18)";
  ctx.fill();
}

/* -------------------------------------------------------------------------- */
/* Benchmark: nodes / response time per level                                 */
/* -------------------------------------------------------------------------- */
export function drawBenchChart(canvas, rows, height = 230) {
  const stage = prepare(canvas, height);
  if (!stage) return;
  const { ctx, width } = stage;
  const { height: h } = stage;
  if (!rows || !rows.length) {
    ctx.fillStyle = COLORS.dim;
    ctx.font = "500 10px ui-monospace, monospace";
    ctx.fillText("no benchmark rows", 12, h / 2);
    return;
  }
  const left = 34;
  const right = 58;
  const rowHeight = Math.min(46, (h - 24) / rows.length);
  const maxNodes = Math.max(...rows.map((row) => row.avg_nodes), 1);

  rows.forEach((row, index) => {
    const top = 14 + index * rowHeight;
    const barW = Math.max(3, ((row.avg_nodes / maxNodes) * (width - left - right)));
    const centerY = top + rowHeight / 2;

    ctx.fillStyle = COLORS.text;
    ctx.font = "600 11px Manrope, sans-serif";
    ctx.textBaseline = "middle";
    ctx.fillText(row.level, 4, centerY - 6);

    ctx.fillStyle = COLORS.dim;
    ctx.font = "500 8px ui-monospace, monospace";
    ctx.fillText(`d${row.avg_depth}`, 4, centerY + 7);

    const gradient = ctx.createLinearGradient(left, 0, left + barW, 0);
    gradient.addColorStop(0, index === rows.length - 1 ? "rgba(201,161,92,0.9)" : "rgba(55,224,200,0.9)");
    gradient.addColorStop(1, index === rows.length - 1 ? "rgba(201,161,92,0.25)" : "rgba(55,224,200,0.2)");
    ctx.fillStyle = gradient;
    roundRect(ctx, left, centerY - 9, barW, 16, 8);
    ctx.fill();

    ctx.fillStyle = COLORS.text;
    ctx.font = "500 9px ui-monospace, monospace";
    ctx.textBaseline = "middle";
    ctx.fillText(`${Math.round(row.avg_nodes / 100) / 10}k`, left + barW + 6, centerY - 5);
    ctx.fillStyle = COLORS.dim;
    ctx.fillText(`${row.avg_ms} ms`, left + barW + 6, centerY + 6);
  });

  ctx.strokeStyle = COLORS.line;
  ctx.beginPath();
  ctx.moveTo(left, 6);
  ctx.lineTo(left, h - 6);
  ctx.stroke();
}

/* -------------------------------------------------------------------------- */
/* G4 pruning ablation                                                        */
/* -------------------------------------------------------------------------- */
export function drawG4Chart(canvas, rows, height = 230) {
  const stage = prepare(canvas, height);
  if (!stage) return;
  const { ctx, width, height: h } = stage;
  if (!rows || !rows.length) {
    ctx.fillStyle = COLORS.dim;
    ctx.font = "500 10px ui-monospace, monospace";
    ctx.fillText("no ablation rows", 12, h / 2);
    return;
  }
  const pad = { left: 34, right: 10, top: 22, bottom: 26 };
  const innerW = width - pad.left - pad.right;
  const innerH = h - pad.top - pad.bottom;
  const max = Math.max(...rows.map((row) => row.no_pruning), 1);
  const groupW = innerW / rows.length;
  const barW = Math.min(20, groupW * 0.28);

  ctx.strokeStyle = COLORS.line;
  ctx.font = "500 8px ui-monospace, monospace";
  for (let i = 0; i <= 4; i += 1) {
    const y = pad.top + (innerH / 4) * i;
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(width - pad.right, y);
    ctx.stroke();
    ctx.fillStyle = COLORS.dim;
    ctx.fillText(`${Math.round((max * (1 - i / 4)) / 1000)}k`, 2, y + 3);
  }

  rows.forEach((row, index) => {
    const center = pad.left + groupW * (index + 0.5);
    const noH = (row.no_pruning / max) * innerH;
    const prH = (row.pruning / max) * innerH;
    const baseY = pad.top + innerH;

    ctx.fillStyle = "rgba(201,161,92,0.75)";
    roundRect(ctx, center - barW - 2, baseY - noH, barW, noH, 3);
    ctx.fill();

    const gradient = ctx.createLinearGradient(0, baseY - prH, 0, baseY);
    gradient.addColorStop(0, "rgba(55,224,200,0.95)");
    gradient.addColorStop(1, "rgba(55,224,200,0.3)");
    ctx.fillStyle = gradient;
    roundRect(ctx, center + 2, baseY - prH, barW, prH, 3);
    ctx.fill();

    ctx.fillStyle = COLORS.teal;
    ctx.font = "500 8px ui-monospace, monospace";
    ctx.textAlign = "center";
    ctx.fillText(`${Math.round(row.saved_pct)}%`, center + barW / 2, baseY - prH - 6);

    ctx.fillStyle = COLORS.dim;
    ctx.font = "500 8.5px Manrope, sans-serif";
    const label = row.position;
    ctx.fillText(label, center, baseY + 14);
    ctx.textAlign = "left";
  });
}

/* -------------------------------------------------------------------------- */
/* Latency                                                                    */
/* -------------------------------------------------------------------------- */
export function drawLatencyChart(canvas, rows, height = 170) {
  const stage = prepare(canvas, height);
  if (!stage) return;
  const { ctx, width, height: h } = stage;
  if (!rows || !rows.length) {
    ctx.fillStyle = COLORS.dim;
    ctx.font = "500 10px ui-monospace, monospace";
    ctx.fillText("no latency rows", 12, h / 2);
    return;
  }
  const left = 28;
  const right = 94;
  const rowH = Math.min(42, (h - 18) / rows.length);
  const max = Math.max(...rows.map((row) => row.max_ms), 1);

  rows.forEach((row, index) => {
    const y = 12 + index * rowH + rowH / 2;
    const p95W = (row.p95_ms / max) * (width - left - right);
    const maxW = (row.max_ms / max) * (width - left - right);
    ctx.fillStyle = COLORS.text;
    ctx.font = "600 10px Manrope, sans-serif";
    ctx.fillText(row.level, 2, y + 3);

    ctx.fillStyle = "rgba(255,255,255,0.06)";
    roundRect(ctx, left, y - 7, width - left - right, 14, 7);
    ctx.fill();

    ctx.fillStyle = "rgba(55,224,200,0.35)";
    roundRect(ctx, left, y - 7, Math.max(3, maxW), 14, 7);
    ctx.fill();

    ctx.fillStyle = COLORS.teal;
    roundRect(ctx, left, y - 7, Math.max(3, p95W), 14, 7);
    ctx.fill();

    const textX = left + maxW + 8;
    ctx.fillStyle = COLORS.text;
    ctx.font = "500 8.5px ui-monospace, monospace";
    ctx.fillText(`${row.p95_ms} ms`, textX, y - 2);
    ctx.fillStyle = COLORS.dim;
    ctx.font = "500 7.5px ui-monospace, monospace";
    ctx.fillText(`max ${row.max_ms}`, textX, y + 8);
  });
}

/* -------------------------------------------------------------------------- */
/* Loss curve                                                                 */
/* -------------------------------------------------------------------------- */
export function drawLossChart(canvas, values, height = 80) {
  const stage = prepare(canvas, height);
  if (!stage) return;
  const { ctx, width, height: h } = stage;
  if (!values || !values.length) {
    ctx.fillStyle = COLORS.dim;
    ctx.font = "500 9px ui-monospace, monospace";
    ctx.fillText("model not trained yet", 8, h / 2);
    return;
  }
  const max = Math.max(...values);
  const min = Math.min(...values);
  const span = max - min || 1;
  const x = (i) => 6 + (i / Math.max(1, values.length - 1)) * (width - 12);
  const y = (v) => 8 + (1 - (v - min) / span) * (h - 20);

  ctx.beginPath();
  values.forEach((v, i) => (i === 0 ? ctx.moveTo(x(i), y(v)) : ctx.lineTo(x(i), y(v))));
  ctx.strokeStyle = COLORS.violet;
  ctx.lineWidth = 1.5;
  ctx.stroke();

  ctx.lineTo(x(values.length - 1), h);
  ctx.lineTo(x(0), h);
  ctx.closePath();
  const gradient = ctx.createLinearGradient(0, 0, 0, h);
  gradient.addColorStop(0, "rgba(139,125,255,0.25)");
  gradient.addColorStop(1, "rgba(139,125,255,0)");
  ctx.fillStyle = gradient;
  ctx.fill();

  ctx.fillStyle = COLORS.dim;
  ctx.font = "500 8px ui-monospace, monospace";
  ctx.textAlign = "right";
  ctx.fillText(`InfoNCE ${max.toFixed(2)} → ${min.toFixed(2)}`, width - 8, h - 6);
  ctx.textAlign = "left";
}

export { COLORS };
