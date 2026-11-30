// 经理运营仪表盘：只读取后端统计数据，图表使用原生 SVG/CSS 渲染。
const $ = (id) => document.getElementById(id);
const escapeHtml = (value) => String(value ?? "").replace(/[&<>\"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[char]));
let dashboardData = null;
async function api(path, options = {}) {
  const response = await fetch(path, { headers: { "Content-Type": "application/json", ...(options.headers || {}) }, ...options });
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || "请求失败");
  return response.json();
}
function renderTrend(days) {
  const target = $("daily-trend");
  if (!days.length) { target.innerHTML = '<div class="empty">暂无趋势数据</div>'; return; }
  const width = 720; const height = 250; const pad = { top: 22, right: 22, bottom: 38, left: 34 };
  const max = Math.max(1, ...days.flatMap((item) => [item.total || 0, item.handoff || 0, item.resolved || 0]));
  const x = (index) => pad.left + (index * (width - pad.left - pad.right) / Math.max(1, days.length - 1));
  const y = (value) => height - pad.bottom - ((value || 0) / max) * (height - pad.top - pad.bottom);
  const points = (key) => days.map((item, index) => `${x(index).toFixed(1)},${y(item[key]).toFixed(1)}`).join(" ");
  const grid = [0, .5, 1].map((ratio) => { const gy = y(max * ratio); return `<line x1="${pad.left}" y1="${gy}" x2="${width - pad.right}" y2="${gy}" class="trend-grid"/><text x="${pad.left - 10}" y="${gy + 4}" text-anchor="end" class="trend-axis">${Math.round(max * ratio)}</text>`; }).join("");
  const labels = days.map((item, index) => `<text x="${x(index)}" y="${height - 10}" text-anchor="middle" class="trend-axis">${escapeHtml((item.date || "").slice(5))}</text>`).join("");
  const line = (key, color) => `<polyline points="${points(key)}" class="trend-line ${key}" stroke="${color}"/><polyline points="${points(key)}" class="trend-line-shadow ${key}" stroke="${color}"/>${days.map((item, index) => `<circle cx="${x(index)}" cy="${y(item[key])}" r="4.5" class="trend-point ${key}" fill="${color}"><title>${escapeHtml((item.date || "").slice(5))} ${key === "total" ? "全部" : key === "handoff" ? "转人工" : "已解决"} ${item[key] || 0}</title></circle>`).join("")}`;
  target.innerHTML = `<svg class="trend-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-label="近七日全部、转人工和已解决工单趋势"><defs><filter id="line-shadow"><feGaussianBlur stdDeviation="4"/></filter></defs>${grid}${line("total", "#67e8c3")}${line("handoff", "#f5b84b")}${line("resolved", "#82aaff")}${labels}</svg>`;
}
function renderAgentPerformance(agents) {
  const filter = ($("dashboard-filter").value || "").trim().toLowerCase();
  const filtered = agents.filter((item) => !filter || String(item.agent).toLowerCase().includes(filter));
  $("agent-performance").innerHTML = filtered.length ? filtered.map((item) => { const rate = item.handled ? Math.round(item.resolved / item.handled * 100) : 0; return `<div class="agent-row"><div class="agent-row-top"><b>${escapeHtml(item.agent)}</b><span>${item.resolved}/${item.handled} 已解决</span></div><div class="agent-progress"><i style="width:${rate}%"></i></div><small>${item.open} 条处理中 · 解决率 ${rate}%</small></div>`; }).join("") : '<div class="empty">没有匹配的坐席</div>';
}
function renderRoutingMix(data) {
  const total = Math.max(0, data.total || 0); const auto = Math.max(0, data.auto_count || 0); const human = Math.max(0, data.human_total ?? data.escalated_count ?? 0); const safeTotal = Math.max(1, auto + human, total);
  const autoRatio = Math.min(1, auto / safeTotal); const circumference = 2 * Math.PI * 78; const autoLength = circumference * autoRatio;
  $("routing-donut").innerHTML = `<circle cx="110" cy="110" r="78" class="donut-track"/><circle cx="110" cy="110" r="78" class="donut-ring donut-ring-human" stroke-dasharray="${circumference} ${circumference}" stroke-dashoffset="0"/><circle cx="110" cy="110" r="78" class="donut-ring donut-ring-auto" stroke-dasharray="${autoLength} ${circumference - autoLength}" stroke-dashoffset="0" transform="rotate(-90 110 110)"/>`;
  $("donut-rate").textContent = data.auto_rate == null ? "-" : `${Math.round(data.auto_rate * 100)}%`;
  $("mix-legend").innerHTML = `<div class="mix-legend-row"><i class="legend-swatch auto"></i><span>AI 自动处理</span><b>${auto}</b><em>${Math.round(autoRatio * 100)}%</em></div><div class="mix-legend-row"><i class="legend-swatch human"></i><span>转人工处理</span><b>${human}</b><em>${Math.round((human / safeTotal) * 100)}%</em></div><div class="mix-total">共计 ${total} 张工单</div>`;
}
function renderCategories(distribution) {
  const filter = ($("dashboard-filter").value || "").trim().toLowerCase();
  const entries = Object.entries(distribution || {}).filter(([name]) => !filter || name.toLowerCase().includes(filter));
  const max = Math.max(1, ...entries.map(([, count]) => count || 0));
  $("category-distribution").innerHTML = entries.length ? entries.map(([name, count], index) => `<div class="category-row"><div class="category-label"><span class="category-rank">${String(index + 1).padStart(2, "0")}</span><span>${escapeHtml(name)}</span><b>${count}</b></div><div class="category-track"><i style="width:${Math.max(4, (count || 0) / max * 100)}%"></i></div></div>`).join("") : '<div class="empty">没有匹配的分类</div>';
}
function percent(value) { return value == null ? "-" : `${Math.round(value * 100)}%`; }
function renderRagQuality(data) { const quality = data.rag_quality || {}; const cache = quality.cache || {}; const layers = quality.cache_layers || cache.layer_hits || {}; const cacheRate = cache.hit_rate == null ? 0 : Math.max(0, Math.min(1, cache.hit_rate)); $("rag-recall").textContent = percent(quality.recall_at_5); $("rag-precision-1").textContent = percent(quality.precision_at_1); $("rag-precision-3").textContent = percent(quality.precision_at_3); $("rag-hit-rate").textContent = percent(quality.hit_rate); $("rag-guard-rate").textContent = percent(quality.guard_pass_rate); $("rag-llm-saved").textContent = cache.llm_saved ?? "0"; $("rag-cache-rate").textContent = percent(cache.hit_rate); $("rag-memory-hit").textContent = layers.memory ?? 0; $("rag-redis-hit").textContent = layers.redis ?? 0; $("rag-semantic-hit").textContent = layers.semantic ?? 0; $("rag-vector-hit").textContent = layers.vector ?? 0; $("rag-direct-rate").textContent = percent(quality.direct_answer_rate); $("rag-eval-count").textContent = `${quality.case_count || 0} 条评测样本`; const orbit = document.querySelector(".cache-orbit"); if (orbit) orbit.style.setProperty("--cache-rate", `${cacheRate * 100}%`); }
function renderVisuals(data) { renderRoutingMix(data); renderTrend(data.daily_workload || []); renderCategories(data.category_distribution || {}); renderAgentPerformance(data.agent_performance || []); renderRagQuality(data); }
async function loadDashboard() {
  const data = await api("/api/metrics");
  dashboardData = data;
  $("m-total").textContent = data.total ?? "-"; $("m-auto-rate").textContent = data.auto_rate == null ? "-" : `${Math.round(data.auto_rate * 100)}%`;
  $("m-human-total").textContent = data.human_total ?? "-"; $("m-human-rate").textContent = data.human_resolution_rate == null ? "-" : `${Math.round(data.human_resolution_rate * 100)}%`;
  $("m-sla").textContent = data.sla_breached ?? "-"; $("m-latency").textContent = data.avg_latency_ms == null ? "-" : `${data.avg_latency_ms} ms`;
  renderVisuals(data);
}
async function loadStats() {
  const data = await api("/api/stats");
  const questions = (data.top_questions || []).slice(0, 5).map((item) => `<span>${escapeHtml(item.question)} (${item.count})</span>`).join("") || "暂无高频问题";
  const tags = Object.entries(data.feedback_tags || {}).map(([key, value]) => `<span>${escapeHtml(key)} ${value}</span>`).join("") || "暂无反馈标签";
  $("manager-stats").innerHTML = `<div class="stat-block"><b>高频问题</b><div class="stat-tags">${questions}</div></div><div class="stat-block"><b>反馈标签</b><div class="stat-tags">${tags}</div></div>`;
}
async function loadAfterSales() {
  const type = $("manager-after-sale-type").value;
  const status = $("manager-after-sale-status").value;
  const order = $("manager-after-sale-order").value.trim();
  const params = new URLSearchParams({ limit: "100" });
  if (type) params.set("request_type", type);
  if (status) params.set("status", status);
  if (order) params.set("order_id", order);
  const items = await api(`/api/manager/after-sales?${params.toString()}`);
  $("after-sale-count").textContent = `${items.length} 条申请`;
  $("manager-after-sale-list").innerHTML = items.length ? items.map((item) => `<button class="after-sale-queue-row" data-request-no="${escapeHtml(item.request_no || "")}"><span class="after-sale-queue-main"><b>${escapeHtml(item.request_type_label || "售后申请")}</b><small>${escapeHtml(item.request_no || "")}</small></span><span>${escapeHtml(item.order_id || "无订单号")}</span><span class="after-sale-status">${escapeHtml(item.status_label || "处理中")}</span><span>${escapeHtml(item.source_assigned_to || "未分配")}</span><time>${escapeHtml(item.updated_at || item.created_at || "")}</time></button>`).join("") : '<div class="empty">暂无匹配的售后申请</div>';
  document.querySelectorAll("[data-request-no]").forEach((button) => button.addEventListener("click", () => loadAfterSaleAudit(button.dataset.requestNo)));
}
async function loadAfterSaleAudit(requestNo) {
  const panel = $("manager-after-sale-audit");
  try {
    const result = await api(`/api/manager/after-sales/${encodeURIComponent(requestNo)}/audit`);
    const rows = (result.audit || []).map((item) => `<div class="audit-timeline-row"><time>${escapeHtml(item.created_at || "")}</time><b>${escapeHtml(item.action_label || "系统记录")}</b><span>${escapeHtml(item.operator || "系统")}</span><p>${escapeHtml(item.detail || "")}</p></div>`).join("");
    const attempts = (result.attempts || []).map((item) => `<div class="audit-timeline-row attempt-row"><time>${escapeHtml(item.created_at || "")}</time><b>第 ${escapeHtml(item.attempt_no || "")} 次提交：${escapeHtml(item.status === "failed" ? "失败" : item.status === "succeeded" ? "成功" : "执行中")}</b><span>${escapeHtml(item.operator || "系统")}</span><p>${escapeHtml(item.error_message || item.result || "")}</p></div>`).join("");
    panel.classList.remove("hidden");
    panel.innerHTML = `<div class="after-sale-audit-head"><b>${escapeHtml(result.request?.request_type_label || "售后申请")} ${escapeHtml(result.request?.request_no || requestNo)}</b><button class="btn btn-ghost btn-xs" type="button" id="close-after-sale-audit">关闭</button></div>${attempts}${rows || '<div class="empty">暂无审计记录</div>'}`;
    $("close-after-sale-audit").addEventListener("click", () => panel.classList.add("hidden"));
  } catch (error) {
    window.alert(error.message);
  }
}
function formatNumber(value) { return value == null || Number.isNaN(Number(value)) ? "-" : Number(value).toLocaleString("zh-CN"); }
function formatPercent(value, digits = 1) { return value == null || Number.isNaN(Number(value)) ? "-" : `${(Number(value) * 100).toFixed(digits)}%`; }
function formatScore(value) { return value == null || Number.isNaN(Number(value)) ? "-" : Number(value).toFixed(2); }
function renderMarketDelayImpact(buckets, association) {
  if (!buckets || !buckets.length) { $("market-delay-impact").innerHTML = '<div class="empty">暂无延迟数据</div>'; return; }
  const rows = buckets.map((row) => {
    const rate = row.low_score_rate == null ? "" : row.low_score_rate >= 0.5 ? " market-hot" : "";
    return `<tr><td>${escapeHtml(row.bucket)}</td><td>${formatNumber(row.orders)}</td><td class="market-rate${rate}">${formatPercent(row.low_score_rate)}</td><td>${formatScore(row.avg_review_score)}</td><td>${formatPercent(row.share)}</td></tr>`;
  }).join("");
  const note = association && association.chi2 != null
    ? `<p class="market-association-note">卡方检验 n=${formatNumber(association.n)} · χ²=${association.chi2} · ${association.p_value != null && association.p_value < 0.001 ? "p<0.001" : `p=${association.p_value}`} · Cramér's V=${association.cramers_v} · 优势比 ${association.odds_ratio ?? "—"}</p>`
    : "";
  $("market-delay-impact").innerHTML = `<table class="market-table"><thead><tr><th>交付分组</th><th>订单</th><th>差评率</th><th>均分</th><th>占比</th></tr></thead><tbody>${rows}</tbody></table>${note}`;
}
function stageValue(value, unit) {
  if (value == null) return "—";
  return `${Number(value).toFixed(2)} ${unit === "days" ? "天" : "小时"}`;
}
function renderMarketFulfillment(data) {
  const target = $("market-fulfillment");
  const stages = data && data.stages;
  if (!stages || !stages.length) { target.innerHTML = '<div class="empty">暂无可拆解的履约阶段</div>'; return; }
  const maxShare = Math.max(1, ...stages.map((row) => (row.median_share || 0) * 100));
  const rows = stages.map((row) => {
    const unit = row.unit === "days" ? "天" : "小时";
    const width = Math.max(2, (row.median_share || 0) * 100 / maxShare * 100);
    return `<div class="market-stage-row"><div class="market-stage-top"><b>${escapeHtml(row.label)}</b><em>占总时长 ${formatPercent(row.median_share)}</em></div><div class="market-stage-track"><i style="width:${width}%"></i></div><div class="market-stage-meta"><span>中位 ${stageValue(row.median, row.unit)}</span><span>P90 ${stageValue(row.p90, row.unit)}</span><span class="late">延迟 ${stageValue(row.late_median, row.unit)}</span><span>准时 ${stageValue(row.ontime_median, row.unit)}</span><b>${row.late_vs_ontime == null ? "—" : `${row.late_vs_ontime}×`}</b></div></div>`;
  }).join("");
  const total = `<p class="market-stage-total">整单中位 ${data.total_median_days == null ? "—" : `${data.total_median_days} 天`} · P90 ${data.total_p90_days == null ? "—" : `${data.total_p90_days} 天`} · 样本 ${formatNumber(data.sample_orders)} 单</p>`;
  target.innerHTML = rows + total;
}
function renderMarketReviewResponse(data) {
  const target = $("market-review-response");
  if (!data || data.median_hours == null) { target.innerHTML = '<div class="empty">暂无评价时延数据</div>'; return; }
  const byScore = (data.by_score || []).map((row) => `<div class="market-response-score"><span>${row.score} 分</span><i style="width:${Math.max(3, (row.median_hours || 0) / Math.max(1, ...(data.by_score || []).map((item) => item.median_hours || 0)) * 100)}%"></i><b>${row.median_hours == null ? "—" : `${row.median_hours}h`}</b></div>`).join("");
  const lowHigh = data.low_vs_high || {};
  target.innerHTML = `<div class="market-response-kpis"><div><strong>${data.median_hours}h</strong><span>中位提交时延</span></div><div><strong>${formatPercent(data.within_24h_rate)}</strong><span>24 小时内</span></div><div><strong>${formatPercent(data.within_48h_rate)}</strong><span>48 小时内</span></div></div><div class="market-response-scores">${byScore}</div><p class="market-response-note">差评 ${lowHigh.low_median_hours ?? "—"}h vs 好评 ${lowHigh.high_median_hours ?? "—"}h（${lowHigh.ratio ?? "—"} 倍）。该指标只反映评价提交节奏，不代表人工客服响应速度。</p>`;
}
function renderMarketPriority(rows) {
  const target = $("market-priority-categories");
  if (!rows || !rows.length) { target.innerHTML = '<div class="empty">暂无品类数据</div>'; return; }
  const max = Math.max(1, ...rows.map((row) => row.low_score_orders_est || 0));
  target.innerHTML = rows.map((row, index) => {
    const width = Math.max(4, (row.low_score_orders_est || 0) / max * 100);
    return `<div class="market-priority-row"><div class="market-priority-top"><span class="market-rank">${String(index + 1).padStart(2, "0")}</span><b>${escapeHtml(row.display_label || row.category)}</b><em>约 ${formatNumber(row.low_score_orders_est)} 单差评</em></div><div class="market-priority-track"><i style="width:${width}%"></i></div><small>订单 ${formatNumber(row.orders)} · 差评率 ${formatPercent(row.low_score_rate)} · 延迟率 ${formatPercent(row.late_rate)} · 取消率 ${formatPercent(row.cancel_rate)}</small></div>`;
  }).join("");
}
function renderMarketStatus(counts) {
  const target = $("market-status-row");
  if (!counts || !Object.keys(counts).length) { target.innerHTML = '<div class="empty">暂无状态数据</div>'; return; }
  const order = [["待发货", "pending"], ["运输中", "shipping"], ["已完成", "done"], ["已取消", "canceled"], ["其他", "other"]];
  target.innerHTML = order.map(([name, key]) => `<span class="market-status-chip market-status-${key}"><small>${escapeHtml(name)}</small><b>${formatNumber(counts[name] || 0)}</b></span>`).join("");
}
function renderMarketServiceEvents(rows) {
  const target = $("market-service-intents");
  if (!rows || !rows.length) { target.innerHTML = '<div class="empty">暂无工单映射数据</div>'; return; }
  const max = Math.max(1, ...rows.map((row) => row.signal_orders || 0));
  const statusOrder = [["待发货", "pending"], ["运输中", "shipping"], ["已完成", "done"], ["已取消", "canceled"]];
  target.innerHTML = rows.map((row) => {
    const tone = row.priority === "高" ? "hot" : row.priority === "中" ? "warm" : row.priority === "待补充" ? "gap" : "calm";
    const count = row.signal_orders == null ? "待补充" : `${formatNumber(row.signal_orders)} 单`;
    const share = row.share_of_orders == null ? "—" : formatPercent(row.share_of_orders);
    const width = row.signal_orders == null ? 0 : Math.max(3, row.signal_orders / max * 100);
    const status = statusOrder
      .map(([name]) => [name, (row.status_counts_system || {})[name] || 0])
      .filter(([, value]) => value > 0)
      .map(([name, value]) => `<span class="market-intent-status-item">${name} ${formatNumber(value)}</span>`)
      .join("") || '<span class="market-intent-status-item">无订单</span>';
    const groups = (row.top_product_groups || []).map((item) => `${escapeHtml(item.group)} ${formatNumber(item.orders)}`).join(" · ") || "—";
    const meta = [
      `<span>${row.after_sale_label ? `售后：${escapeHtml(row.after_sale_label)}` : "不生成售后申请"}</span>`,
      row.handling_role ? `<span>建议：${escapeHtml(row.handling_role)}</span>` : "",
      `<span class="${row.requires_human ? "human" : "auto"}">${row.requires_human ? "需转人工" : "可自动处理"}</span>`,
    ].filter(Boolean).join("");
    return `<div class="market-intent-row market-intent-${tone}"><div class="market-intent-head"><span class="market-intent-category">${escapeHtml(row.category)}</span><span class="market-intent-badge">${escapeHtml(row.priority)}</span><b>${count}</b><em>${share}</em></div><div class="market-intent-track" aria-hidden="true"><i style="width:${width}%"></i></div><div class="market-intent-meta">${meta}</div><p class="market-intent-signal"><span>关联信号：${escapeHtml(row.signal_label)}</span><small>${escapeHtml(row.basis || "")}</small></p><div class="market-intent-status"><span>系统状态</span>${status}</div><p class="market-intent-groups">Top 商品分组：${groups}</p><p class="market-intent-action">${escapeHtml(row.action || "")}</p></div>`;
  }).join("");
}
function renderMarketTrend(rows) {
  const target = $("market-monthly-trend");
  const data = (rows || []).filter((row) => !row.is_partial && (row.orders || 0) > 0);
  if (!data.length) { target.innerHTML = '<div class="empty">暂无完整月份数据</div>'; return; }
  const width = 760; const height = 260; const pad = { top: 18, right: 44, bottom: 42, left: 44 };
  const plotW = width - pad.left - pad.right; const plotH = height - pad.top - pad.bottom;
  const maxOrders = Math.max(1, ...data.map((row) => row.orders || 0));
  const maxLate = Math.max(1, ...data.map((row) => (row.late_rate || 0) * 100));
  const lateScale = maxLate * 1.12;
  const x = (index) => pad.left + (data.length === 1 ? plotW / 2 : index * plotW / (data.length - 1));
  const yOrders = (value) => pad.top + plotH - (value / maxOrders) * plotH;
  const yLate = (value) => pad.top + plotH - (value / lateScale) * plotH;
  const barW = Math.max(5, Math.min(26, plotW / data.length * 0.58));
  const grid = [0, 0.5, 1].map((ratio) => {
    const gy = pad.top + plotH * (1 - ratio);
    return `<line x1="${pad.left}" y1="${gy}" x2="${width - pad.right}" y2="${gy}" class="market-trend-grid"/><text x="${pad.left - 8}" y="${gy + 4}" text-anchor="end" class="market-trend-axis">${Math.round(maxOrders * ratio)}</text><text x="${width - pad.right + 8}" y="${gy + 4}" class="market-trend-axis">${(lateScale * ratio).toFixed(1)}%</text>`;
  }).join("");
  const bars = data.map((row, index) => `<rect x="${(x(index) - barW / 2).toFixed(1)}" y="${yOrders(row.orders).toFixed(1)}" width="${barW.toFixed(1)}" height="${(pad.top + plotH - yOrders(row.orders)).toFixed(1)}" rx="2" class="market-trend-bar"><title>${escapeHtml(row.month)} 订单 ${formatNumber(row.orders)}</title></rect>`).join("");
  const points = data.map((row, index) => `${x(index).toFixed(1)},${yLate((row.late_rate || 0) * 100).toFixed(1)}`).join(" ");
  const dots = data.map((row, index) => `<circle cx="${x(index).toFixed(1)}" cy="${yLate((row.late_rate || 0) * 100).toFixed(1)}" r="3.5" class="market-trend-point"><title>${escapeHtml(row.month)} 延迟率 ${formatPercent(row.late_rate)}</title></circle>`).join("");
  const labelStep = Math.ceil(data.length / 8);
  const labels = data.map((row, index) => (index % labelStep === 0 || index === data.length - 1) ? `<text x="${x(index).toFixed(1)}" y="${height - 12}" text-anchor="middle" class="market-trend-axis" transform="rotate(-35 ${x(index).toFixed(1)} ${height - 12})">${escapeHtml(row.month)}</text>` : "").join("");
  target.innerHTML = `<svg class="market-trend-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" role="img" aria-label="月度订单量与延迟率"><title>月度订单量与延迟率</title>${grid}${bars}<polyline points="${points}" class="market-trend-line"/>${dots}${labels}</svg>`;
}
function renderMarketProvenance(data) {
  const source = data.source || {}; const dataset = source.dataset || {}; const totals = source.totals || {};
  const files = source.files || []; const ordersFile = files.find((item) => item.table === "orders");
  const safeUrl = (url) => /^https:\/\//.test(String(url || "")) ? escapeHtml(url) : "#";
  const generatedAt = data.generated_at ? `${String(data.generated_at).replace("T", " ").replace("Z", "")} UTC` : "-";
  $("market-provenance").innerHTML = `<div class="market-provenance-head"><b>${escapeHtml(dataset.name || "Olist 公开数据")}</b><span>${escapeHtml(dataset.license || "许可信息未提供")}</span></div><div class="market-provenance-meta"><span>数据生成 ${escapeHtml(generatedAt)}</span><span>发布方 ${escapeHtml(dataset.publisher || "-")}</span><span>下载时间 ${escapeHtml(source.retrieved_at || "-")}</span><span>${files.length} 个文件 · ${formatNumber(totals.rows)} 行</span>${ordersFile ? `<span>订单表 SHA-256 ${escapeHtml((ordersFile.sha256 || "").slice(0, 16))}…</span>` : ""}</div><div class="market-provenance-note">口径映射：外部订单状态 → 本系统订单状态；原始品类 → 系统商品分组；7 类工单为关联信号，不等同于系统实际工单量。</div><div class="market-provenance-links"><a href="${safeUrl(dataset.homepage)}" target="_blank" rel="noopener noreferrer">公开仓库</a><a href="${safeUrl(dataset.kaggle_url)}" target="_blank" rel="noopener noreferrer">Kaggle 发布页</a><span>运行 <code>python scripts/fetch_market_data.py --verify-only</code> 可复核完整性</span></div>`;
}
function renderMarketUnavailable(message) {
  $("market-period").textContent = "数据未生成";
  ["market-orders", "market-review", "market-low-score", "market-late", "market-severe-late", "market-peak"].forEach((id) => { $(id).textContent = "-"; });
  $("market-orders-foot").textContent = "外部真实数据";
  $("market-peak-foot").textContent = "完整月份";
  $("market-status-row").innerHTML = '<div class="empty">暂无状态数据</div>';
  $("market-delay-impact").innerHTML = '<div class="empty">暂无延迟数据</div>';
  $("market-priority-categories").innerHTML = '<div class="empty">暂无品类数据</div>';
  $("market-fulfillment").innerHTML = '<div class="empty">暂无履约阶段数据</div>';
  $("market-review-response").innerHTML = '<div class="empty">暂无评价时延数据</div>';
  $("market-service-intents").innerHTML = '<div class="empty">暂无工单映射数据</div>';
  $("market-monthly-trend").innerHTML = '<div class="empty">暂无趋势数据</div>';
  $("market-recommendations").innerHTML = '<li class="empty">暂无建议</li>';
  $("market-provenance").innerHTML = `<div class="empty">${escapeHtml(message || "分析数据加载失败")}。请运行 <code>python scripts/build_market_insights.py</code> 生成数据。</div>`;
}
function renderMarketInsights(data) {
  if (!data || !data.available) { renderMarketUnavailable(data && data.reason); return; }
  const overview = data.overview || {}; const period = data.period || {}; const summary = data.monthly_summary || {}; const peak = summary.peak || null;
  $("market-period").textContent = `${formatNumber(overview.orders)} 单 · ${period.start || "-"} ~ ${period.end || "-"}`;
  $("market-orders").textContent = formatNumber(overview.orders);
  $("market-orders-foot").textContent = `${period.start || "-"} ~ ${period.end || "-"}`;
  $("market-review").textContent = formatScore(overview.avg_review_score);
  $("market-low-score").textContent = formatPercent(overview.low_score_rate);
  $("market-late").textContent = formatPercent(overview.late_rate);
  $("market-severe-late").textContent = formatPercent(overview.severe_late_rate);
  $("market-peak").textContent = peak ? peak.month : "-";
  $("market-peak-foot").textContent = peak ? `${formatNumber(peak.orders)} 单 · 均值 ${summary.peak_vs_average}x` : "完整月份";
  renderMarketStatus(overview.status_counts_system);
  renderMarketDelayImpact(data.delay_impact && data.delay_impact.buckets, data.association);
  renderMarketPriority(data.priority_category_groups || data.priority_categories);
  renderMarketFulfillment(data.fulfillment_stages);
  renderMarketReviewResponse(data.review_response);
  renderMarketServiceEvents(data.service_events && data.service_events.rows);
  renderMarketTrend(data.monthly);
  $("market-recommendations").innerHTML = (data.recommendations || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("") || '<li class="empty">暂无建议</li>';
  renderMarketProvenance(data);
}
async function loadMarketInsights() {
  try {
    const data = await api("/api/insights/market");
    renderMarketInsights(data);
  } catch (error) {
    renderMarketUnavailable(error.message || "分析数据加载失败");
  }
}
$("refresh-dashboard-btn").addEventListener("click", () => Promise.all([loadDashboard(), loadStats(), loadAfterSales(), loadMarketInsights()]));
$("dashboard-filter").addEventListener("input", () => { if (dashboardData) { renderCategories(dashboardData.category_distribution || {}); renderAgentPerformance(dashboardData.agent_performance || []); } });
$("refresh-after-sale-btn").addEventListener("click", loadAfterSales);
$("manager-after-sale-type").addEventListener("change", loadAfterSales);
$("manager-after-sale-status").addEventListener("change", loadAfterSales);
$("logout-btn").addEventListener("click", async () => { await fetch("/api/logout", { method: "POST" }); window.location.href = "/login"; });
window.addEventListener("DOMContentLoaded", async () => {
  try { const me = await api("/api/me"); if (me.role !== "manager") { window.location.href = me.role === "admin" ? "/admin" : me.role === "agent" ? "/staff" : "/"; return; } $("manager-username").textContent = `经理：${me.username}`; await Promise.all([loadDashboard(), loadStats(), loadAfterSales(), loadMarketInsights()]); } catch (_) { window.location.href = "/login"; }
});
