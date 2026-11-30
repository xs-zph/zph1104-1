"""把公开订单事件展开为本系统口径的服务事件表。

一个订单可能同时命中多个事件（例如既延迟又差评），因此这里生成的是
“订单—事件关联”，不是系统实际工单。字段与 Web 系统保持一致：

- ``system_status``：本系统订单状态（待发货 / 运输中 / 已完成 / 已取消）
- ``category``：本系统 7 类工单
- ``after_sale_type``：本系统售后申请类型（cancel / return / refund / repair，或 None）
- ``handling_role``：建议处理角色
- ``requires_human``：是否必须人工处理

明细只保留每个分类最多 3 条脱敏样例，聚合量写入 ``insights.json``，避免把
10 万级事件明细提交进仓库。
"""
from __future__ import annotations

import pandas as pd

from analysis import service_mapping

SAMPLE_LIMIT = 3
DURABLE_GROUPS = frozenset({"数码电子", "家居生活"})


def _event_masks(orders: pd.DataFrame) -> dict[str, pd.Series]:
    """返回 7 类工单对应的可观测订单事件掩码。"""
    low_score = orders["review_score"].le(2)
    canceled = orders["order_status"].isin(["canceled", "unavailable"])
    durable = orders["primary_category"].map(service_mapping.category_group).isin(DURABLE_GROUPS)
    return {
        "late": orders["is_late"].fillna(False).astype(bool),
        "return_proxy": canceled,
        "low_score": low_score,
        "durable_low": low_score & durable,
        "dispute": canceled & low_score,
        "manual": orders["is_severe_late"].fillna(False).astype(bool) & low_score,
    }


def _status_counts(frame: pd.DataFrame) -> dict[str, int]:
    if frame.empty:
        return {status: 0 for status in service_mapping.SYSTEM_STATUS_ORDER}
    counts = frame["order_status"].map(service_mapping.system_status).value_counts()
    return {
        status: int(counts.get(status, 0))
        for status in service_mapping.SYSTEM_STATUS_ORDER
    }


def _top_groups(frame: pd.DataFrame) -> list[dict]:
    if frame.empty:
        return []
    groups = frame["primary_category"].map(service_mapping.category_group).value_counts()
    # “其他”多为无商品明细的订单，不参与分组优先级展示。
    groups = groups[groups.index != "其他"].head(3)
    return [{"group": str(group), "orders": int(count)} for group, count in groups.items()]


def _samples(frame: pd.DataFrame, after_sale_type: str | None) -> list[dict]:
    samples = []
    for _, row in frame.sort_values("order_id").head(SAMPLE_LIMIT).iterrows():
        delay = row.get("delay_days")
        review = row.get("review_score")
        samples.append(
            {
                "order_id": str(row["order_id"]),
                "system_status": service_mapping.system_status(row["order_status"]),
                "product_group": service_mapping.category_group(row["primary_category"]),
                "after_sale_type": after_sale_type,
                "delay_days": None if pd.isna(delay) else int(round(float(delay))),
                "review_score": None if pd.isna(review) else int(review),
            }
        )
    return samples


def build_service_events(orders: pd.DataFrame) -> dict:
    """生成系统口径的服务事件表（聚合 + 少量样例）。"""
    masks = _event_masks(orders)
    total_orders = len(orders)
    rows = []
    linked_events = 0
    unique_orders: set[str] = set()

    for rule in service_mapping.SERVICE_INTENT_RULES:
        category = rule["category"]
        operations = service_mapping.CATEGORY_OPERATIONS[category]
        mask = masks.get(rule["signal"])
        if mask is None:
            frame = orders.iloc[0:0]
            count = None
            share = None
        else:
            frame = orders[mask]
            count = int(len(frame))
            share = round(count / total_orders, 4) if total_orders else None
            linked_events += count
            unique_orders.update(str(value) for value in frame["order_id"])

        delays = frame["delay_days"].dropna() if not frame.empty else pd.Series(dtype=float)
        reviews = frame["review_score"].dropna() if not frame.empty else pd.Series(dtype=float)
        after_sale_type = operations["after_sale_type"]
        rows.append(
            {
                **rule,
                "signal_orders": count,
                "share_of_orders": share,
                "priority": service_mapping.intent_priority(category, share),
                "after_sale_type": after_sale_type,
                "after_sale_label": service_mapping.AFTER_SALE_LABELS.get(after_sale_type),
                "handling_role": operations["handling_role"],
                "requires_human": operations["requires_human"],
                "status_counts_system": _status_counts(frame),
                "top_product_groups": _top_groups(frame),
                "avg_delay_days": round(float(delays.mean()), 1) if len(delays) else None,
                "avg_review_score": round(float(reviews.mean()), 3) if len(reviews) else None,
                "samples": _samples(frame, after_sale_type),
            }
        )

    return {
        "rows": rows,
        "linked_events": linked_events,
        "unique_orders": len(unique_orders),
        "note": (
            "同一订单可命中多个工单分类，linked_events 为关联事件数，不能当作系统实际工单量；"
            "unique_orders 为去重后的订单数。"
        ),
    }
