/** Laboratory dashboard: benchmarks, embedding map and live match runner. */
import { EmbeddingCloud } from "./embedding.js?v=52";

const CLUSTER_COLORS = ["#37e0c8", "#c9a15c", "#8b7dff", "#6fe6ff", "#ff8a9a"];

export function createLab(deps) {
  return new Lab(deps);
}

class Lab {
  constructor(deps) {
    this.deps = deps;
    this.data = null;
    this.loading = false;
    this.cloud = null;
    this.job = null;
    this.pollTimer = null;
    this.bind();
  }

  bind() {
    const { levelKeys, levelMeta } = this.deps;
    const options = levelKeys
      .map((key) => `<option value="${key}">${levelMeta[key].title} · ${key}</option>`)
      .join("");
    for (const id of ["lab-white", "lab-black"]) {
      const select = document.getElementById(id);
      if (select) select.innerHTML = options;
    }
    const white = document.getElementById("lab-white");
    const black = document.getElementById("lab-black");
    if (white) white.value = "L2";
    if (black) black.value = "L1";
    document.getElementById("lab-run")?.addEventListener("click", () => this.startJob());
  }

  async load() {
    if (this.loading) return;
    if (this.data) {
      this.redraw();
      return;
    }
    this.loading = true;
    try {
      const data = await this.deps.api.lab();
      this.data = data;
      this.render(data);
      this.loading = false;
      window.setTimeout(() => this.redraw(), 120);
    } catch (error) {
      this.loading = false;
      this.deps.toast(error.message, "error");
    }
  }

  redraw() {
    if (!this.data) return;
    const { drawBenchChart, drawG4Chart, drawLatencyChart, drawLossChart } = this.deps;
    drawBenchChart(document.getElementById("bench-chart"), this.data.benchmark?.summary || []);
    drawG4Chart(document.getElementById("g4-chart"), this.data.g4 || []);
    drawLatencyChart(document.getElementById("latency-chart"), this.data.latency || []);
    const report = this.data.contrastive;
    if (report?.training?.loss) {
      drawLossChart(document.getElementById("loss-chart"), downsample(report.training.loss, 80));
    }
    this.cloud?.resize();
  }

  render(data) {
    const { fmtNodes } = this.deps;
    const benchmark = data.benchmark || { rows: [], summary: [] };
    const g4 = data.g4 || [];

    const totalSamples = benchmark.rows.length;
    setText("stat-nodes", totalSamples ? String(totalSamples) : "—");

    const noPruning = g4.reduce((sum, row) => sum + row.no_pruning, 0);
    const pruning = g4.reduce((sum, row) => sum + row.pruning, 0);
    const saved = noPruning ? Math.round((1 - pruning / noPruning) * 1000) / 10 : null;
    setText("stat-prune", saved == null ? "—" : `${saved}%`);
    setText("g4-summary", noPruning
      ? `${(noPruning / 1000).toFixed(0)}k → ${(pruning / 1000).toFixed(0)}k nodes · ${saved}% saved`
      : "no data");

    const report = data.contrastive;
    const accuracy = report?.training?.value_accuracy;
    setText("stat-acc", accuracy == null ? "—" : `${ Math.round(accuracy * 100)}%`);

    const table = document.getElementById("bench-table");
    if (table) {
      const summary = benchmark.summary || [];
      table.innerHTML = `<div class="row head"><span>Bot</span><span>Depth</span><span>Nodes</span><span>Move time</span></div>` +
        summary.map((row) => `<div class="row"><b>${this.deps.levelMeta[row.level]?.title || row.level}</b><span>d${row.avg_depth}</span><span>${fmtNodes(row.avg_nodes)}</span><span class="${row.max_ms < 2000 ? "good" : ""}">${row.avg_ms} ms</span></div>`).join("");
    }

    this.renderContrastive(report);
  }

  renderContrastive(report) {
    const { drawLossChart, levelMeta } = this.deps;
    const retrieval = document.getElementById("embed-retrieval");
    const accuracy = document.getElementById("embed-accuracy");
    const positions = document.getElementById("embed-positions");
    const dim = document.getElementById("embed-dim");
    const tag = document.getElementById("embed-tag");
    const clusterList = document.getElementById("cluster-list");
    const canvas = document.getElementById("embed-canvas");

    if (!report) {
      if (tag) tag.textContent = "model not trained";
      for (const el of [retrieval, accuracy, positions, dim]) if (el) el.textContent = "—";
      if (clusterList) clusterList.innerHTML = '<div class="cluster-item"><span>Run <code>tools/train_contrastive.py</code> to build the embedding map.</span></div>';
      drawLossChart(document.getElementById("loss-chart"), []);
      return;
    }

    const training = report.training || {};
    const model = report.model || {};
    if (retrieval) retrieval.textContent = training.retrieval_top1 == null ? "—" : `${(training.retrieval_top1 * 100).toFixed(0)}%`;
    if (accuracy) accuracy.textContent = training.value_accuracy == null ? "—" : `${(training.value_accuracy * 100).toFixed(0)}%`;
    if (positions) positions.textContent = model.positions ? model.positions.toLocaleString() : "—";
    if (dim) dim.textContent = `${model.dim_in || "?"} → ${model.dim_out || "?"}`;
    if (tag) tag.textContent = model.games ? `contrastive · ${model.games} games` : "contrastive_report.json";

    drawLossChart(document.getElementById("loss-chart"), downsample(training.loss || [], 80));

    if (clusterList) {
      clusterList.innerHTML = (report.clusters || []).map((cluster, index) =>
        `<div class="cluster-item">
          <i style="background:${CLUSTER_COLORS[index % CLUSTER_COLORS.length]}"></i>
          <span>${cluster.label}</span>
          <b>${Math.round((cluster.win_rate || 0) * 100)}%</b>
        </div>`
      ).join("") || '<div class="cluster-item"><span>No clusters in report.</span></div>';
    }

    if (canvas && report.pca?.points?.length) {
      if (!this.cloud) this.cloud = new EmbeddingCloud(canvas, canvas);
      this.cloud.setData(report.pca.points, report.clusters || []);
      window.setTimeout(() => this.cloud.resize(), 120);
    }
  }

  async startJob() {
    if (this.job?.status === "running") return;
    const white = document.getElementById("lab-white")?.value || "L2";
    const black = document.getElementById("lab-black")?.value || "L1";
    const games = Number(document.getElementById("lab-games")?.value || 4);
    const maxPlies = Number(document.getElementById("lab-plies")?.value || 100);
    const button = document.getElementById("lab-run");
    if (button) button.disabled = true;
    setHidden("lab-progress", false);
    setText("lab-progress-text", `0 / ${games}`);
    const fill = document.getElementById("lab-progress-fill");
    if (fill) fill.style.width = "0%";
    try {
      const response = await this.deps.api.quickmatch({
        white,
        black,
        games,
        max_plies: maxPlies,
        movetime_ms: 150,
      });
      this.job = response.job;
      this.renderJob();
      this.poll();
    } catch (error) {
      this.deps.toast(error.message, "error");
      if (button) button.disabled = false;
    }
  }

  poll() {
    window.clearTimeout(this.pollTimer);
    if (!this.job) return;
    this.deps.api.job(this.job.id)
      .then((response) => {
        this.job = response.job;
        this.renderJob();
        if (this.job.status === "running") {
          this.pollTimer = window.setTimeout(() => this.poll(), 700);
        } else {
          const button = document.getElementById("lab-run");
          if (button) button.disabled = false;
          if (this.job.status === "done") {
            this.deps.toast(`Batch complete · ${this.job.white_wins}–${this.job.draws}–${this.job.black_wins}`);
          } else if (this.job.status === "error") {
            this.deps.toast(this.job.error || "Batch failed", "error");
          }
        }
      })
      .catch((error) => {
        this.deps.toast(error.message, "error");
        const button = document.getElementById("lab-run");
        if (button) button.disabled = false;
      });
  }

  renderJob() {
    const job = this.job;
    if (!job) return;
    const fill = document.getElementById("lab-progress-fill");
    const percent = job.games ? (job.completed / job.games) * 100 : 0;
    if (fill) fill.style.width = `${percent}%`;
    setText("lab-progress-text", `${job.completed} / ${job.games} · ${job.elapsed}s`);
    setText("lab-progress-score", `${job.white_wins} – ${job.draws} – ${job.black_wins}`);
    const results = document.getElementById("lab-results");
    if (results) {
      results.innerHTML = (job.rows || []).slice().reverse().map((row) =>
        `<div class="lab-result">
          <span>#${row.game} · ${this.deps.levelMeta[job.white]?.code || job.white} vs ${this.deps.levelMeta[job.black]?.code || job.black}</span>
          <b>${row.result} · ${row.plies} plies</b>
        </div>`
      ).join("");
    }
    if (job.status === "running") {
      setText("lab-progress-text", `${job.completed} / ${job.games} · game ${job.current?.game || 1} · ply ${job.current?.ply || 0}`);
    }
  }
}

function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function setHidden(id, hidden) {
  const el = document.getElementById(id);
  if (el) el.hidden = hidden;
}

function downsample(values, max) {
  if (!Array.isArray(values) || values.length <= max) return values || [];
  const stride = values.length / max;
  return Array.from({ length: max }, (_, index) => values[Math.floor(index * stride)]);
}
