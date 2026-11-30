"""把指标结果输出为 Markdown 报告和 Web 可读取的 insights.json。"""
from __future__ import annotations

from pathlib import Path

from analysis import __version__ as ANALYSIS_VERSION
from analysis import dataset, service_mapping

FIGURE_CAPTIONS = {
    "status_distribution.png": "订单状态分布",
    "monthly_orders.png": "完整月份的订单量与延迟交付率",
    "delay_impact.png": "交付延迟与差评率",
    "priority_categories.png": "按「订单量 × 差评率」排序的原始品类",
    "late_states.png": "高延迟区域（源数据地区字段，样本 ≥ 500 单）",
    "service_intents.png": "系统 7 类工单对应的服务事件量",
    "fulfillment_stages.png": "履约阶段耗时拆解与延迟放大倍数",
}


def _pct(value, digits: int = 1, empty: str = "—") -> str:
    if value is None:
        return empty
    return f"{float(value) * 100:.{digits}f}%"


def _num(value, digits: int = 0, empty: str = "—") -> str:
    if value is None:
        return empty
    return f"{float(value):,.{digits}f}"


def _cell(value) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(item) for item in row) + " |")
    return "\n".join(lines)


def _figure(figures: list[str], name: str) -> str:
    if name not in figures:
        return ""
    caption = FIGURE_CAPTIONS.get(name, name)
    return f"\n![{caption}](figures/{name})\n"


def render_markdown(insights: dict, figures: list[str]) -> str:
    source = insights.get("source", {})
    data = source.get("dataset", {})
    overview = insights.get("overview", {})
    period = insights.get("period") or {}
    quality = insights.get("quality", {})
    lines: list[str] = []

    lines.append("# 电商客服运营数据分析报告（外部真实数据 · 系统口径映射）")
    lines.append("")
    lines.append(
        f"> 生成时间：{insights.get('generated_at', '—')}  \n"
        f"> 数据期间：{period.get('start', '—')} 至 {period.get('end', '—')}  \n"
        f"> 分析模块：analysis v{ANALYSIS_VERSION}  \n"
        f"> 原始数据：{data.get('name', '—')}"
    )
    lines.append("")
    lines.append(
        "本报告由 `scripts/build_market_insights.py` 从公开 CSV 计算生成，"
        "不包含手工编造或大模型生成的业务数字。报告把外部订单事件映射到本系统的"
        "订单状态、商品分组和 7 类工单，映射规则见第 2 节。"
    )
    lines.append("")

    # ---- 1. 数据来源 ----
    lines.append("## 1. 数据来源与真实性核验")
    lines.append("")
    lines.append(
        f"- 发布方：{data.get('publisher', '—')}\n"
        f"- 镜像仓库：{data.get('homepage', '—')}\n"
        f"- 原始发布页：{data.get('kaggle_url', '—')}\n"
        f"- 许可证：{data.get('license', '—')}\n"
        f"- 下载时间：{source.get('retrieved_at', '—')}\n"
        f"- 文件总数：{source.get('totals', {}).get('files', '—')}，"
        f"总行数：{_num(source.get('totals', {}).get('rows'))}"
    )
    lines.append("")
    file_rows = []
    for item in source.get("files", []):
        file_rows.append(
            [
                item.get("name"),
                item.get("table"),
                _num(item.get("rows")),
                _num(item.get("bytes")),
                (item.get("sha256") or "")[:16],
            ]
        )
    lines.append(_table(["文件", "数据表", "行数", "字节数", "SHA-256（前 16 位）"], file_rows))
    lines.append("")
    lines.append(
        "完整 SHA-256 保存在 `data/external/olist/manifest.json`。复核命令：\n\n"
        "```bash\npython scripts/fetch_market_data.py --verify-only\n```"
    )
    lines.append("")

    # ---- 2. 口径 ----
    lines.append("## 2. 分析口径")
    lines.append("")
    definitions = insights.get("definitions", {})
    for key, value in definitions.items():
        lines.append(f"- **{key}**：{value}")
    lines.append("")

    alignment = insights.get("system_alignment", {})
    status_map = alignment.get("order_status_map", {})
    if status_map:
        lines.append("### 2.1 订单状态映射（外部数据 → 本系统）")
        lines.append("")
        map_rows = [[source, target] for source, target in status_map.items()]
        lines.append(_table(["外部订单状态", "本系统订单状态"], map_rows))
        lines.append("")
        system_counts = overview.get("status_counts_system", {})
        lines.append(
            "本系统口径下的订单分布："
            + "，".join(f"{name} {_num(count)} 单" for name, count in system_counts.items())
            + "。"
        )
        lines.append("")

    service_events = insights.get("service_events", {})
    intents = service_events.get("rows", [])
    if intents:
        lines.append("### 2.2 工单分类关联信号")
        lines.append("")
        lines.append(
            "下表把外部订单事件映射到本系统 7 类工单。`关联订单` 是可观测的信号量，"
            "**不是系统实际工单量**；无法从数据源推导的分类会明确标记为“待补充”。"
        )
        lines.append("")
        intent_rows = [
            [
                row.get("category"),
                row.get("signal_label"),
                _num(row.get("signal_orders")) if row.get("signal_orders") is not None else "待补充",
                _pct(row.get("share_of_orders")) if row.get("share_of_orders") is not None else "—",
                row.get("priority"),
                row.get("basis"),
            ]
            for row in intents
        ]
        lines.append(_table(["本系统工单分类", "关联信号", "关联订单", "占订单比", "优先级", "信号说明"], intent_rows))
        lines.append("")

        lines.append("### 2.3 系统服务事件表")
        lines.append("")
        lines.append(
            f"把同一批订单事件展开为系统字段后，共 {_num(service_events.get('linked_events'))} 条"
            f"关联事件，涉及 {_num(service_events.get('unique_orders'))} 个去重订单。"
            "每条事件都带有本系统订单状态、售后申请类型、建议处理角色和是否转人工标记；"
            "同一订单可命中多个分类，事件数不能相加当作工单总量。"
        )
        lines.append("")
        event_rows = []
        for row in intents:
            status_text = " / ".join(
                f"{status} {_num(count)}"
                for status, count in row.get("status_counts_system", {}).items()
                if count
            ) or "—"
            groups = "、".join(
                f"{item['group']} {_num(item['orders'])}"
                for item in row.get("top_product_groups", [])
            ) or "—"
            event_rows.append(
                [
                    row.get("category"),
                    row.get("after_sale_label") or "不生成售后申请",
                    row.get("handling_role") or "—",
                    "是" if row.get("requires_human") else "否",
                    _num(row.get("signal_orders")) if row.get("signal_orders") is not None else "待补充",
                    status_text,
                    groups,
                    row.get("avg_delay_days") if row.get("avg_delay_days") is not None else "—",
                ]
            )
        lines.append(
            _table(
                ["工单分类", "售后类型", "建议角色", "需转人工", "关联订单", "系统订单状态分布", "Top 商品分组", "平均延迟（天）"],
                event_rows,
            )
        )
        lines.append("")
        lines.append(
            "售后类型沿用系统 `cancel / return / refund / repair` 取值；"
            "物流查询、商品咨询、发票问题和人工处理工单不生成售后申请。"
            "`待补充` 表示数据源没有对应字段，而不是 0。"
        )
        lines.append("")

        sample_rows = []
        for row in intents:
            for sample in row.get("samples", []):
                sample_rows.append(
                    [
                        row.get("category"),
                        sample.get("order_id"),
                        sample.get("system_status"),
                        sample.get("product_group"),
                        service_mapping.AFTER_SALE_LABELS.get(sample.get("after_sale_type")) or "—",
                        sample.get("delay_days") if sample.get("delay_days") is not None else "—",
                        sample.get("review_score") if sample.get("review_score") is not None else "—",
                    ]
                )
        if sample_rows:
            lines.append("**事件样例（每个分类最多 3 条，均为公开数据中的真实订单）**")
            lines.append("")
            lines.append(
                _table(
                    ["工单分类", "订单号", "系统订单状态", "商品分组", "售后类型", "延迟天数", "评分"],
                    sample_rows,
                )
            )
            lines.append("")

    raw_category_count = alignment.get("raw_category_count")
    if raw_category_count:
        unmapped = alignment.get("unmapped_categories") or []
        if unmapped:
            lines.append(
                f"品类映射覆盖：{raw_category_count} 个原始品类中有 {len(unmapped)} 个未命中系统商品分组"
                f"（{'、'.join(unmapped)}），已临时归入“其他”，需要补充映射。"
            )
        else:
            lines.append(
                f"品类映射覆盖：{raw_category_count} 个原始品类全部命中系统商品分组，无未映射项。"
            )
        lines.append("")

    # ---- 3. 核心指标 ----
    lines.append("## 3. 核心指标")
    lines.append("")
    overview_rows = [
        ["订单总数", _num(overview.get("orders"))],
        ["已签收订单", f"{_num(overview.get('delivered'))}（{_pct(overview.get('delivered_rate'))}）"],
        ["取消订单", f"{_num(overview.get('canceled'))}（{_pct(overview.get('canceled_rate'))}）"],
        ["有评价订单", f"{_num(overview.get('reviewed_orders'))}（覆盖率 {_pct(overview.get('review_coverage'))}）"],
        ["平均评分", f"{overview.get('avg_review_score', '—')} / 5"],
        ["差评率（≤ 2 分）", _pct(overview.get("low_score_rate"))],
        ["1 星评价占比", _pct(overview.get("one_star_rate"))],
        ["延迟交付率", f"{_pct(overview.get('late_rate'))}（{_num(overview.get('late_orders'))} 单）"],
        ["严重延迟率（≥ 8 天）", f"{_pct(overview.get('severe_late_rate'))}（{_num(overview.get('severe_late_orders'))} 单）"],
        ["平均延迟天数", f"{overview.get('avg_delay_days', '—')} 天（负数表示提前）"],
        ["商品 GMV（价格 + 运费）", f"R$ {_num(overview.get('gmv'), 2)}"],
        ["客单价", f"R$ {_num(overview.get('avg_order_value'), 2)}"],
    ]
    lines.append(_table(["指标", "数值"], overview_rows))
    lines.append("")
    lines.append(_figure(figures, "status_distribution.png"))

    # ---- 4. 关键发现 ----
    lines.append("## 4. 关键发现")
    lines.append("")

    lines.append("### 4.1 交付延迟与满意度")
    lines.append("")
    delay = insights.get("delay_impact", {})
    bucket_rows = []
    for row in delay.get("buckets", []):
        bucket_rows.append(
            [
                row.get("bucket"),
                _num(row.get("orders")),
                _pct(row.get("share")),
                row.get("avg_review_score", "—"),
                _pct(row.get("low_score_rate")),
                _pct(row.get("five_star_rate")),
            ]
        )
    lines.append(_table(["交付分组", "订单数", "占比", "平均评分", "差评率", "五星率"], bucket_rows))
    lines.append("")
    comparison = delay.get("late_vs_ontime") or {}
    if comparison:
        lines.append(
            f"延迟订单差评率为 {_pct(comparison.get('late_low_score_rate'))}，"
            f"准时/提前订单为 {_pct(comparison.get('ontime_low_score_rate'))}，"
            f"前者约为后者的 {comparison.get('low_score_rate_ratio', '—')} 倍。"
            f"延迟天数与评分的 Pearson 相关系数为 {delay.get('correlation', '—')}。"
        )
        lines.append("")

    association = insights.get("association") or {}
    if association.get("chi2") is not None:
        p_value = association.get("p_value")
        p_text = "p < 0.001" if p_value is not None and p_value < 0.001 else f"p = {p_value}"
        ci = association.get("odds_ratio_ci95") or [None, None]
        lines.append(
            "**统计检验**：对“是否延迟 × 是否差评”做 2×2 卡方检验（自由度 1），"
            f"n = {_num(association.get('n'))}，χ² = {association.get('chi2')}，{p_text}，"
            f"Cramér's V = {association.get('cramers_v')}；"
            f"延迟订单的差评优势比为 {association.get('odds_ratio')}"
            f"（95% CI {ci[0]}–{ci[1]}）。"
            "关联在统计上显著，但卡方检验只说明关联存在，不证明因果。"
        )
        lines.append("")
    lines.append(_figure(figures, "delay_impact.png"))

    lines.append("### 4.2 履约阶段耗时与瓶颈定位")
    lines.append("")
    fulfillment = insights.get("fulfillment_stages") or {}
    stage_rows = []
    for row in fulfillment.get("stages", []):
        unit = "小时" if row.get("unit") == "hours" else "天"
        stage_rows.append(
            [
                row.get("label"),
                unit,
                _num(row.get("median"), 2),
                _num(row.get("p90"), 2),
                _pct(row.get("median_share")),
                _num(row.get("late_median"), 2),
                _num(row.get("ontime_median"), 2),
                row.get("late_vs_ontime", "—"),
            ]
        )
    lines.append(
        f"对 {_num(fulfillment.get('sample_orders'))} 个已签收且时间戳完整的订单拆解履约过程："
        f"从下单到签收的中位总时长为 {_num(fulfillment.get('total_median_days'), 2)} 天，"
        f"P90 为 {_num(fulfillment.get('total_p90_days'), 2)} 天。"
    )
    lines.append("")
    lines.append(
        _table(
            ["履约阶段", "单位", "中位耗时", "P90", "占总时长", "延迟订单中位", "准时订单中位", "延迟/准时"],
            stage_rows,
        )
    )
    lines.append("")
    bottleneck = fulfillment.get("late_vs_ontime") or {}
    if bottleneck:
        unit = "天" if bottleneck.get("stage") == "transit" else "小时"
        lines.append(
            f"延迟主要发生在“{bottleneck.get('label')}”：延迟订单该阶段中位耗时 "
            f"{_num(bottleneck.get('late_median'), 2)} {unit}，准时订单为 "
            f"{_num(bottleneck.get('ontime_median'), 2)} {unit}，"
            f"约为 {bottleneck.get('ratio')} 倍。"
            "这意味着客服侧只催订单状态意义有限，需要把承运交接和运输节点数据接入工单，"
            "才能按阶段定位责任方。"
        )
        lines.append("")
    lines.append(_figure(figures, "fulfillment_stages.png"))

    lines.append("### 4.3 评价提交时延")
    lines.append("")
    response = insights.get("review_response") or {}
    low_vs_high = response.get("low_vs_high") or {}
    lines.append(
        f"有 {_num(response.get('answered_orders'))} 条评价同时具备创建和提交时间。"
        f"评价提交时延中位数为 {_num(response.get('median_hours'), 2)} 小时，"
        f"P90 为 {_num(response.get('p90_hours'), 2)} 小时；"
        f"24 小时内提交的比例为 {_pct(response.get('within_24h_rate'))}，"
        f"48 小时内为 {_pct(response.get('within_48h_rate'))}。"
    )
    lines.append("")
    score_rows = [
        [row.get("score"), _num(row.get("orders")), _num(row.get("median_hours"), 2)]
        for row in response.get("by_score", [])
    ]
    lines.append(_table(["评分", "评价数", "中位提交时延（小时）"], score_rows))
    lines.append("")
    if low_vs_high:
        lines.append(
            f"差评（≤ 2 分）与好评（≥ 4 分）的中位提交时延分别为 "
            f"{_num(low_vs_high.get('low_median_hours'), 2)} 小时和 "
            f"{_num(low_vs_high.get('high_median_hours'), 2)} 小时，"
            f"比值为 {low_vs_high.get('ratio', '—')}。"
            "两者差异很小，说明该指标主要反映评价系统的提交节奏，"
            "不能作为“差评客户响应更慢”的证据；报告保留它用于说明边界。"
        )
        lines.append("")

    lines.append("### 4.4 系统商品分组优先级")
    lines.append("")
    group_rows = []
    for row in insights.get("priority_category_groups", []):
        group_rows.append(
            [
                row.get("display_label"),
                _num(row.get("orders")),
                row.get("avg_review_score", "—"),
                _pct(row.get("low_score_rate")),
                _num(row.get("low_score_orders_est")),
                _pct(row.get("late_rate")),
                _pct(row.get("cancel_rate")),
                row.get("top_category_label"),
            ]
        )
    lines.append(
        _table(
            ["系统商品分组", "订单数", "平均评分", "差评率", "预计差评单数", "延迟率", "取消率", "代表品类"],
            group_rows,
        )
    )
    lines.append("")
    lines.append(
        "商品分组是把原始英文品类按系统运营习惯聚合后的口径，用于减少长尾品类噪声；"
        "原始品类明细见 4.8 节。"
    )
    lines.append("")

    lines.append("### 4.5 工单分类服务事件")
    lines.append("")
    lines.append(
        "下图展示本系统 7 类工单对应的可观测订单事件量。物流查询和商品咨询的关联量最大；"
        "退款纠纷和人工处理工单的绝对量不大，但按系统路由规则仍应优先转人工。"
        "完整事件字段、状态分布和订单样例见 2.3 节。"
    )
    lines.append("")
    lines.append(_figure(figures, "service_intents.png"))

    lines.append("### 4.6 月度趋势与旺季")
    lines.append("")
    summary = insights.get("monthly_summary", {})
    peak = summary.get("peak") or {}
    trough = summary.get("trough") or {}
    lines.append(
        f"完整月份为 {summary.get('complete_month_range', {}).get('start', '—')} 至 "
        f"{summary.get('complete_month_range', {}).get('end', '—')}，"
        f"平均每月 {_num(summary.get('average_orders'), 1)} 单。"
        f"峰值出现在 {peak.get('month', '—')}（{_num(peak.get('orders'))} 单，"
        f"为均值的 {summary.get('peak_vs_average', '—')} 倍），"
        f"谷值为 {trough.get('month', '—')}（{_num(trough.get('orders'))} 单）。"
    )
    lines.append("")
    lines.append(_figure(figures, "monthly_orders.png"))

    lines.append("### 4.7 支付方式与区域（源数据字段）")
    lines.append("")
    payment_rows = []
    for row in insights.get("payment_types", []):
        payment_rows.append(
            [
                row.get("payment_type"),
                _num(row.get("orders")),
                _pct(row.get("order_share")),
                _num(row.get("payment_value"), 2),
                row.get("avg_installments", "—"),
                _pct(row.get("installment_over_1_rate")),
            ]
        )
    lines.append(_table(["支付方式", "订单数", "订单占比", "支付金额", "平均分期", "分期 > 1 占比"], payment_rows))
    lines.append("")
    worst_rows = []
    for row in insights.get("worst_late_states", []):
        worst_rows.append(
            [
                row.get("state"),
                _num(row.get("orders")),
                _pct(row.get("late_rate")),
                row.get("avg_review_score", "—"),
                _pct(row.get("low_score_rate")),
            ]
        )
    lines.append(_table(["源数据地区", "订单数", "延迟率", "平均评分", "差评率"], worst_rows))
    lines.append("")
    lines.append(
        "上表保留数据源的巴西州字段，仅用于分析区域差异；经理仪表盘和客服运营口径不直接展示州名。"
    )
    lines.append("")
    lines.append(_figure(figures, "late_states.png"))

    lines.append("### 4.8 原始品类明细（附录）")
    lines.append("")
    priority_rows = []
    for row in insights.get("priority_categories", []):
        priority_rows.append(
            [
                row.get("display_label"),
                row.get("category"),
                row.get("category_group"),
                _num(row.get("orders")),
                row.get("avg_review_score", "—"),
                _pct(row.get("low_score_rate")),
                _num(row.get("low_score_orders_est")),
                _pct(row.get("late_rate")),
                _pct(row.get("cancel_rate")),
            ]
        )
    lines.append(
        _table(
            ["品类", "原始品类", "系统分组", "订单数", "平均评分", "差评率", "预计差评单数", "延迟率", "取消率"],
            priority_rows,
        )
    )
    lines.append("")
    lines.append(_figure(figures, "priority_categories.png"))

    # ---- 5. 落地建议 ----
    lines.append("## 5. 对 AI 客服系统的落地建议")
    lines.append("")
    for index, text in enumerate(insights.get("recommendations", []), start=1):
        lines.append(f"{index}. {text}")
    lines.append("")

    # ---- 6. 质量与局限 ----
    lines.append("## 6. 数据质量与局限")
    lines.append("")
    lines.append(
        f"- 原始评价 {_num(quality.get('review_rows_raw'))} 行，按订单去重后 "
        f"{_num(quality.get('review_rows_after_dedupe'))} 行，删除重复评价 "
        f"{_num(quality.get('review_duplicates_removed'))} 行。"
    )
    lines.append(f"- 有 {_num(quality.get('orders_without_items'))} 个订单没有商品明细，归入 unknown 品类。")
    lines.append(f"- 有 {_num(quality.get('delivered_missing_delivery_date'))} 个已签收订单缺少签收时间，不参与延迟率计算。")
    negative = quality.get("negative_stage_durations") or {}
    if negative:
        lines.append(
            "履约阶段耗时存在时间戳倒挂：审批段 "
            f"{_num(negative.get('approval_hours'))} 单、交接段 "
            f"{_num(negative.get('handoff_hours'))} 单、运输段 "
            f"{_num(negative.get('transit_days'))} 单；这些记录按缺失处理，不参与阶段中位数。"
        )
    lines.append(
        f"- 有 {_num(quality.get('delivered_missing_carrier_date'))} 个已签收订单缺少交运时间，"
        "无法拆解卖家交接与承运阶段。"
    )
    lines.append(f"- 商品表有 {_num(quality.get('products_missing_category'))} 条商品缺少品类，按 unknown 处理。")
    lines.append(
        "- 数据集来自巴西市场（2016-09 至 2018-10），不能直接外推为中国市场的绝对水平；"
        "结论更适合用于验证分析方法和客服运营假设。"
    )
    lines.append(
        "- 延迟与差评是相关关系，不是因果；可能同时受到品类、地区、卖家等混杂因素影响。"
    )
    lines.append(
        "- 评价去重保留最新一条，若同一订单多次评价含义不同，可能损失部分信息。"
    )
    lines.append(
        "- 订单状态、商品分组和 7 类工单均为人工映射；服务事件表按订单事件展开，"
        "同一订单可能同时计入多个工单分类，因此关联事件不能相加当作工单总量。"
        "售后类型、处理角色和转人工标记是运营建议字段，不是数据源原始字段。"
    )
    lines.append(
        "- 数据源不包含发票、退货等字段：退货申请使用取消/无法履约订单近似，"
        "发票问题明确标记为待补充，不以其他指标替代。"
    )
    lines.append(
        "- 源数据地区字段为巴西州，仅用于分析区域差异；仪表盘使用“高延迟区域”表述，"
        "不把巴西地名当作本系统业务区域。"
    )
    lines.append(
        "- 原始数据许可证为 CC BY-NC-SA 4.0，本项目仅用于学习和非商业演示。"
    )
    lines.append("")

    # ---- 7. 复现 ----
    lines.append("## 7. 复现方式")
    lines.append("")
    lines.append("```bash")
    lines.append("pip install -r requirements-analysis.txt")
    lines.append("python scripts/fetch_market_data.py          # 下载并校验 7 个公开 CSV")
    lines.append("python scripts/fetch_market_data.py --verify-only")
    lines.append("python scripts/build_market_insights.py      # 生成 insights.json、图表和本报告")
    lines.append("python -m pytest -q tests/test_market_insights.py")
    lines.append("```")
    lines.append("")

    # ---- 8. 产物 ----
    lines.append("## 8. 产物清单")
    lines.append("")
    lines.append("- `data/external/olist/manifest.json`：来源、行数、字节数和 SHA-256。")
    lines.append("- `data/external/olist/processed/insights.json`：Web 端读取的聚合指标。")
    lines.append("- `reports/market-insights/report.md`：本报告。")
    lines.append("- `reports/market-insights/figures/*.png`：报告图表。")
    lines.append("")
    return "\n".join(lines)


def write_outputs(
    insights: dict,
    data_dir: str | Path,
    report_dir: str | Path,
    figures: list[str],
) -> dict:
    """写入 insights.json 和 Markdown 报告，返回产物路径。"""
    data_dir = Path(data_dir)
    report_dir = Path(report_dir)
    insights_path = dataset.processed_dir(data_dir) / "insights.json"
    dataset.write_json_atomic(insights_path, insights)

    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / "report.md"
    report_path.write_text(render_markdown(insights, figures), encoding="utf-8", newline="\n")
    return {"insights": insights_path, "report": report_path}
