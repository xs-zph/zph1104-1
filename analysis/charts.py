"""生成数据分析报告图表。

图表标签使用英文，避免服务器缺少中文字体时出现方框；正文报告仍为中文。
"""
from __future__ import annotations

from pathlib import Path

TEAL = "#0f766e"
AMBER = "#b76b12"
RED = "#c2463c"
BLUE = "#2563eb"
GRID = "#c9d7d3"
TEXT = "#344b4f"

DELAY_LABELS_EN = {
    "准时或提前": "On time",
    "延迟 1-3 天": "1-3 days late",
    "延迟 4-7 天": "4-7 days late",
    "延迟 8-14 天": "8-14 days late",
    "延迟 15 天以上": "15+ days late",
}

STAGE_LABELS_EN = {
    "approval": "Order approval",
    "handoff": "Seller handoff",
    "transit": "Carrier transit",
}


def _require_matplotlib():
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as error:  # pragma: no cover - 依赖缺失时由脚本给出提示
        raise RuntimeError(
            "缺少 matplotlib，请先执行 pip install -r requirements-analysis.txt"
        ) from error
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "axes.edgecolor": GRID,
            "axes.labelcolor": TEXT,
            "axes.titlecolor": TEXT,
            "xtick.color": TEXT,
            "ytick.color": TEXT,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.alpha": 0.55,
            "grid.linestyle": "--",
            "axes.axisbelow": True,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.unicode_minus": False,
        }
    )
    return plt


def _empty(ax, message: str = "No data"):
    ax.axis("off")
    ax.text(0.5, 0.5, message, ha="center", va="center", color=TEXT, fontsize=12)


def generate_charts(insights: dict, out_dir: str | Path) -> list[str]:
    """生成 PNG 图表并返回文件名列表。"""
    plt = _require_matplotlib()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    generated: list[str] = []

    # ---- 1. 订单状态分布 ----
    overview = insights.get("overview", {})
    status = overview.get("status_counts", {})
    total = overview.get("orders", 0)
    top = sorted(status.items(), key=lambda item: -item[1])[:6]
    rest = total - sum(value for _, value in top)
    labels = [name for name, _ in top] + (["other"] if rest > 0 else [])
    values = [value for _, value in top] + ([rest] if rest > 0 else [])
    figure, axis = plt.subplots(figsize=(7.4, 4.2))
    if values:
        colors = [TEAL, BLUE, AMBER, RED, "#7c3aed", "#0e7490", "#94a3b8"]
        axis.pie(
            values,
            labels=labels,
            colors=colors[: len(values)],
            autopct="%.1f%%",
            startangle=90,
            counterclock=False,
            wedgeprops={"width": 0.42, "edgecolor": "white"},
            textprops={"color": TEXT, "fontsize": 9},
        )
        axis.text(0, 0, f"n={total:,}", ha="center", va="center", fontsize=13, color=TEXT)
        axis.set_title("Order status distribution")
    else:
        _empty(axis)
    figure.tight_layout()
    name = "status_distribution.png"
    figure.savefig(out_dir / name, dpi=150, bbox_inches="tight")
    plt.close(figure)
    generated.append(name)

    # ---- 2. 月度订单量与延迟率 ----
    monthly = [
        row
        for row in insights.get("monthly", [])
        if not row.get("is_partial") and (row.get("orders") or 0) > 0
    ]
    figure, axis = plt.subplots(figsize=(9.4, 4.3))
    if monthly:
        months = [row["month"] for row in monthly]
        orders = [row["orders"] for row in monthly]
        late_rates = [(row.get("late_rate") or 0) * 100 for row in monthly]
        axis.bar(months, orders, color=TEAL, alpha=0.82, label="Orders")
        axis.set_ylabel("Orders")
        axis.set_xlabel("Purchase month")
        axis.tick_params(axis="x", rotation=55, labelsize=8)
        axis2 = axis.twinx()
        axis2.plot(months, late_rates, color=AMBER, marker="o", linewidth=2, label="Late rate")
        axis2.set_ylabel("Late-delivery rate (%)")
        axis2.grid(False)
        axis.set_title("Monthly orders and late-delivery rate (complete months)")
        lines = [axis.patches[0], axis2.lines[0]]
        axis.legend(lines, ["Orders", "Late rate"], loc="upper left", frameon=False, fontsize=9)
    else:
        _empty(axis)
    figure.tight_layout()
    name = "monthly_orders.png"
    figure.savefig(out_dir / name, dpi=150, bbox_inches="tight")
    plt.close(figure)
    generated.append(name)

    # ---- 3. 延迟与差评率 ----
    buckets = insights.get("delay_impact", {}).get("buckets", [])
    figure, axis = plt.subplots(figsize=(8.6, 4.2))
    if buckets:
        labels = [DELAY_LABELS_EN.get(row["bucket"], row["bucket"]) for row in buckets]
        low_rates = [(row.get("low_score_rate") or 0) * 100 for row in buckets]
        avg_scores = [row.get("avg_review_score") or 0 for row in buckets]
        bars = axis.bar(labels, low_rates, color=[TEAL, "#2a9d8f", AMBER, "#d97706", RED])
        axis.set_ylabel("Low-score rate (score <= 2, %)")
        axis.set_xlabel("Delivery delay")
        axis.set_title("Delivery delay vs. low-score rate")
        axis.set_ylim(0, max(low_rates) * 1.25 if low_rates else 1)
        for bar, score in zip(bars, avg_scores):
            axis.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 0.6,
                f"avg {score:.2f}",
                ha="center",
                va="bottom",
                fontsize=8,
                color=TEXT,
            )
    else:
        _empty(axis)
    figure.tight_layout()
    name = "delay_impact.png"
    figure.savefig(out_dir / name, dpi=150, bbox_inches="tight")
    plt.close(figure)
    generated.append(name)

    # ---- 4. 优先品类 ----
    priority = insights.get("priority_categories", [])[:8]
    figure, axis = plt.subplots(figsize=(8.8, 4.5))
    if priority:
        labels = [row["category"] for row in priority][::-1]
        values = [(row.get("low_score_orders_est") or 0) for row in priority][::-1]
        axis.barh(labels, values, color=BLUE, alpha=0.85)
        axis.set_xlabel("Estimated low-score orders (orders x low-score rate)")
        axis.set_title("Customer-service priority categories")
        for index, value in enumerate(values):
            axis.text(value + max(values) * 0.01, index, f"{value:,}", va="center", fontsize=8, color=TEXT)
        axis.set_xlim(0, max(values) * 1.18 if max(values) else 1)
    else:
        _empty(axis)
    figure.tight_layout()
    name = "priority_categories.png"
    figure.savefig(out_dir / name, dpi=150, bbox_inches="tight")
    plt.close(figure)
    generated.append(name)

    # ---- 5. 高延迟区域（数据源地区字段） ----
    worst = insights.get("worst_late_states", [])[:5]
    figure, axis = plt.subplots(figsize=(7.6, 3.8))
    if worst:
        labels = [row["state"] for row in worst][::-1]
        values = [(row.get("late_rate") or 0) * 100 for row in worst][::-1]
        axis.barh(labels, values, color=RED, alpha=0.85)
        axis.set_xlabel("Late-delivery rate (%)")
        axis.set_title("Highest late-delivery rates by source region (>= 500 orders)")
        for index, value in enumerate(values):
            axis.text(value + 0.08, index, f"{value:.1f}%", va="center", fontsize=8, color=TEXT)
        axis.set_xlim(0, max(values) * 1.22 if max(values) else 1)
    else:
        _empty(axis)
    figure.tight_layout()
    name = "late_states.png"
    figure.savefig(out_dir / name, dpi=150, bbox_inches="tight")
    plt.close(figure)
    generated.append(name)

    # ---- 6. 系统工单分类关联信号 ----
    intents = [
        row
        for row in insights.get("service_events", {}).get("rows", [])
        if row.get("signal_orders") is not None
    ]
    figure, axis = plt.subplots(figsize=(8.8, 4.3))
    if intents:
        labels = [row["category_en"] for row in intents][::-1]
        values = [row["signal_orders"] for row in intents][::-1]
        axis.barh(labels, values, color=TEAL, alpha=0.88)
        axis.set_xlabel("Related orders (signal, not ticket count)")
        axis.set_title("System ticket categories mapped to order signals")
        for index, value in enumerate(values):
            axis.text(value + max(values) * 0.01, index, f"{value:,}", va="center", fontsize=8, color=TEXT)
        axis.set_xlim(0, max(values) * 1.18 if max(values) else 1)
    else:
        _empty(axis)
    figure.tight_layout()
    name = "service_intents.png"
    figure.savefig(out_dir / name, dpi=150, bbox_inches="tight")
    plt.close(figure)
    generated.append(name)

    # ---- 7. 履约阶段耗时 ----
    stages = insights.get("fulfillment_stages", {}).get("stages", [])
    figure, (axis_left, axis_right) = plt.subplots(1, 2, figsize=(9.6, 4.0))
    if stages:
        labels = [STAGE_LABELS_EN.get(row["stage"], row["stage"]) for row in stages]
        shares = [(row.get("median_share") or 0) * 100 for row in stages]
        ratios = [row.get("late_vs_ontime") or 0 for row in stages]
        colors = [TEAL, BLUE, AMBER]

        left = 0.0
        for label, share, color in zip(labels, shares, colors):
            axis_left.barh(["Median time"], [share], left=left, color=color, edgecolor="white", label=label)
            if share >= 4:
                axis_left.text(left + share / 2, 0, f"{share:.0f}%", ha="center", va="center",
                               color="white", fontsize=9)
            left += share
        axis_left.set_xlim(0, 100)
        axis_left.set_xlabel("Share of median total lead time (%)")
        axis_left.set_title("Where the time goes")
        axis_left.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=3, frameon=False, fontsize=9)
        axis_left.grid(False)

        bars = axis_right.barh(labels[::-1], ratios[::-1], color=colors[::-1], alpha=0.9)
        axis_right.axvline(1.0, color=RED, linestyle="--", linewidth=1.2)
        axis_right.set_xlabel("Late orders / on-time orders (median duration)")
        axis_right.set_title("Delay amplification by stage")
        for bar, value in zip(bars, ratios[::-1]):
            axis_right.text(value + max(ratios) * 0.02, bar.get_y() + bar.get_height() / 2,
                            f"{value:.2f}x", va="center", fontsize=9, color=TEXT)
        axis_right.set_xlim(0, max(ratios) * 1.2 if max(ratios) else 1)
    else:
        _empty(axis_left)
        _empty(axis_right)
    figure.suptitle("Fulfillment stage decomposition", fontsize=12, color=TEXT)
    figure.tight_layout()
    name = "fulfillment_stages.png"
    figure.savefig(out_dir / name, dpi=150, bbox_inches="tight")
    plt.close(figure)
    generated.append(name)

    return generated
