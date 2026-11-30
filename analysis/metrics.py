"""基于清洗后的 Olist 数据计算客服运营指标。

所有输出都转换为 JSON 安全类型，供 ``insights.json`` 和 Web API 使用。
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from analysis import __version__ as ANALYSIS_VERSION
from analysis import dataset, events, service_mapping
from analysis.etl import COMPLETE_MONTH_END, COMPLETE_MONTH_START, PreparedData

# 优先级和地区榜单的最小样本量，避免小样本极端值误导运营。
MIN_PRIORITY_ORDERS = 100
MIN_PRIORITY_REVIEWS = 30
MIN_STATE_ORDERS = 500

CATEGORY_LABELS_ZH = {
    "bed_bath_table": "床品与卫浴",
    "health_beauty": "健康与美妆",
    "sports_leisure": "运动与休闲",
    "furniture_decor": "家具与家饰",
    "computers_accessories": "电脑配件",
    "housewares": "家居用品",
    "watches_gifts": "手表与礼品",
    "telephony": "手机与通讯",
    "garden_tools": "园艺工具",
    "auto": "汽车用品",
    "toys": "玩具",
    "cool_stuff": "潮流商品",
    "perfumery": "香水",
    "baby": "母婴",
    "electronics": "电子产品",
    "stationery": "文具",
    "fashion_bags_accessories": "箱包配饰",
    "luggage_accessories": "旅行箱包",
    "office_furniture": "办公家具",
    "home_construction": "家装",
    "construction_tools_construction": "建筑工具",
    "furniture_living_room": "客厅家具",
    "kitchen_dining_laundry_garden_furniture": "厨房与餐厅家具",
    "musical_instruments": "乐器",
    "small_appliances": "小家电",
    "air_conditioning": "空调",
    "home_appliances": "家用电器",
    "home_appliances_2": "家用电器（二）",
    "signaling_and_security": "安防",
    "audio": "音频",
    "fashion_shoes": "鞋履",
    "fashion_male_clothing": "男装",
    "fashion_female_clothing": "女装",
    "drinks": "饮料",
    "food": "食品",
    "market_place": "平台集市",
    "telephony_fixed": "固定电话",
    "tablets_printing_image": "平板与打印",
    "fixed_telephony": "固定电话",
    "home_confort": "家居舒适",
    "home_comfort_2": "家居舒适（二）",
    "christmas_supplies": "圣诞用品",
    "flowers": "鲜花",
    "books_general_interest": "大众图书",
    "books_technical": "技术图书",
    "books_imported": "进口图书",
    "cds_dvds_musicals": "CD/DVD/音乐剧",
    "dvds_blu_ray": "DVD/蓝光",
    "music": "音乐",
    "art": "艺术",
    "arts_and_craftmanship": "手工艺",
    "costruction_tools_garden": "建筑园艺工具",
    "construction_tools_safety": "建筑安全用品",
    "construction_tools_lights": "建筑照明",
    "furniture_bedroom": "卧室家具",
    "furniture_mattress_and_upholstery": "床垫与软装",
    "furniture_office": "办公家具",
    "home_appliances_2": "家用电器（二）",
    "kitchen_dining_laundry_garden_furniture": "厨房餐厅与洗衣",
    "la_cuisine": "厨房用品",
    "male_clothing": "男装",
    "female_clothing": "女装",
    "fashion_underwear_beach": "内衣与沙滩",
    "fashion_bags_accessories": "箱包配饰",
    "pet_shop": "宠物用品",
    "agro_industry_and_commerce": "农业与工业",
    "industry_commerce_and_business": "工商业用品",
    "security_and_services": "安防服务",
    "signaling_and_security": "安防",
    "consoles_games": "游戏主机",
    "food_drink": "食品饮料",
    "computers": "电脑整机",
    "small_appliances_home_oven_and_coffee": "烤箱与咖啡机",
    "cine_photo": "摄影摄像",
    "fashio_female_clothing": "女装",
    "party_supplies": "派对用品",
    "diapers_and_hygiene": "纸尿裤与卫生用品",
    "fashion_sport": "运动服饰",
    "portateis_cozinha_e_preparadores_de_alimentos": "便携厨房电器",
    "pc_gamer": "游戏电脑",
    "fashion_childrens_clothes": "童装",
    "unknown": "未知/无商品",
}


def _ratio(numerator: float, denominator: float) -> float | None:
    if not denominator:
        return None
    return round(float(numerator) / float(denominator), 4)


def _round(value, digits: int = 4):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return round(float(value), digits)


def _display_category(category: str) -> str:
    if category in CATEGORY_LABELS_ZH:
        return CATEGORY_LABELS_ZH[category]
    return str(category).replace("_", " ").strip().title()


def _delivered_with_dates(frame: pd.DataFrame) -> pd.Series:
    return (
        frame["order_status"].eq("delivered")
        & frame["order_delivered_customer_date"].notna()
        & frame["order_estimated_delivery_date"].notna()
    )


def _review_stats(frame: pd.DataFrame) -> dict:
    """对已签收且有评价的订单计算满意度指标。"""
    reviewed = frame[frame["review_score"].notna()]
    if reviewed.empty:
        return {
            "reviewed_orders": 0,
            "avg_review_score": None,
            "low_score_rate": None,
            "five_star_rate": None,
        }
    scores = reviewed["review_score"]
    return {
        "reviewed_orders": int(len(reviewed)),
        "avg_review_score": _round(scores.mean(), 3),
        "low_score_rate": _ratio((scores <= 2).sum(), len(scores)),
        "five_star_rate": _ratio((scores == 5).sum(), len(scores)),
    }


def _overview(orders: pd.DataFrame, prepared: PreparedData) -> dict:
    total = len(orders)
    status_counts = (
        orders["order_status"].fillna("unknown").value_counts().sort_values(ascending=False)
    )
    system_counts = orders["order_status"].map(service_mapping.system_status).fillna("其他").value_counts()
    delivered = int(orders["order_status"].eq("delivered").sum())
    canceled = int(orders["order_status"].eq("canceled").sum())
    unavailable = int(orders["order_status"].eq("unavailable").sum())
    reviewed = orders[orders["review_score"].notna()]
    scores = reviewed["review_score"]
    delivered_frame = orders[_delivered_with_dates(orders)]
    delays = delivered_frame["delay_days"]
    item_gmv = float(prepared.item_categories["gmv"].sum())
    orders_with_items = int(orders["item_count"].gt(0).sum())

    return {
        "orders": int(total),
        "status_counts": {str(key): int(value) for key, value in status_counts.items()},
        "status_counts_system": {
            status: int(system_counts.get(status, 0))
            for status in service_mapping.SYSTEM_STATUS_ORDER
        },
        "delivered": delivered,
        "delivered_rate": _ratio(delivered, total),
        "canceled": canceled,
        "canceled_rate": _ratio(canceled, total),
        "unavailable": unavailable,
        "unavailable_rate": _ratio(unavailable, total),
        "reviewed_orders": int(len(reviewed)),
        "review_coverage": _ratio(len(reviewed), total),
        "avg_review_score": _round(scores.mean(), 3) if len(scores) else None,
        "low_score_orders": int((scores <= 2).sum()) if len(scores) else 0,
        "low_score_rate": _ratio((scores <= 2).sum(), len(scores)) if len(scores) else None,
        "five_star_rate": _ratio((scores == 5).sum(), len(scores)) if len(scores) else None,
        "delivered_with_dates": int(len(delivered_frame)),
        "late_orders": int((delays > 0).sum()) if len(delays) else 0,
        "late_rate": _ratio((delays > 0).sum(), len(delays)) if len(delays) else None,
        "severe_late_orders": int((delays >= 8).sum()) if len(delays) else 0,
        "severe_late_rate": _ratio((delays >= 8).sum(), len(delays)) if len(delays) else None,
        "avg_delay_days": _round(delays.mean(), 2) if len(delays) else None,
        "median_delay_days": _round(delays.median(), 2) if len(delays) else None,
        "item_rows": int(prepared.item_categories["item_count"].sum()),
        "gmv": round(item_gmv, 2),
        "avg_order_value": round(item_gmv / orders_with_items, 2) if orders_with_items else None,
    }


def _delay_impact(orders: pd.DataFrame) -> dict:
    frame = orders[_delivered_with_dates(orders) & orders["review_score"].notna()].copy()
    if frame.empty:
        return {"buckets": [], "correlation": None, "late_vs_ontime": None}
    frame["delay_bucket"] = pd.cut(
        frame["delay_days"],
        bins=[-np.inf, 0, 3, 7, 14, np.inf],
        labels=["准时或提前", "延迟 1-3 天", "延迟 4-7 天", "延迟 8-14 天", "延迟 15 天以上"],
        right=True,
    )
    buckets = []
    for label in [
        "准时或提前",
        "延迟 1-3 天",
        "延迟 4-7 天",
        "延迟 8-14 天",
        "延迟 15 天以上",
    ]:
        subset = frame[frame["delay_bucket"] == label]
        scores = subset["review_score"]
        buckets.append(
            {
                "bucket": label,
                "orders": int(len(subset)),
                "share": _ratio(len(subset), len(frame)),
                "avg_review_score": _round(scores.mean(), 3) if len(scores) else None,
                "low_score_rate": _ratio((scores <= 2).sum(), len(scores)) if len(scores) else None,
                "five_star_rate": _ratio((scores == 5).sum(), len(scores)) if len(scores) else None,
            }
        )

    correlation = frame[["delay_days", "review_score"]].corr().iloc[0, 1]
    late = frame[frame["delay_days"] > 0]["review_score"]
    ontime = frame[frame["delay_days"] <= 0]["review_score"]
    late_low = _ratio((late <= 2).sum(), len(late)) if len(late) else None
    ontime_low = _ratio((ontime <= 2).sum(), len(ontime)) if len(ontime) else None
    return {
        "buckets": buckets,
        "correlation": _round(correlation, 4),
        "late_vs_ontime": {
            "late_orders": int(len(late)),
            "late_low_score_rate": late_low,
            "ontime_orders": int(len(ontime)),
            "ontime_low_score_rate": ontime_low,
            "low_score_rate_ratio": round(late_low / ontime_low, 2)
            if late_low is not None and ontime_low else None,
        },
    }


STAGE_DEFS = (
    ("approval", "下单到付款审批", "approval_hours", "hours"),
    ("handoff", "审批到交运", "handoff_hours", "hours"),
    ("transit", "交运到客户签收", "transit_days", "days"),
)


def _fulfillment_stages(orders: pd.DataFrame) -> dict:
    """拆解已签收订单的履约阶段耗时，定位延迟主要发生在哪一段。

    只统计非负耗时；时间倒挂的订单计入质量报告，不参与中位数。
    """
    delivered = orders[orders["order_status"].eq("delivered")]
    total = delivered["total_days"]
    total_valid = total.notna() & (total >= 0)
    if not total_valid.any():
        return {"sample_orders": 0, "total_median_days": None, "stages": [], "late_vs_ontime": None}

    stages = []
    for key, label, column, unit in STAGE_DEFS:
        values = delivered[column]
        valid = values.notna() & (values >= 0)
        subset = delivered[valid]
        median = subset[column].median() if len(subset) else None
        p90 = subset[column].quantile(0.9) if len(subset) else None

        share_valid = valid & total_valid & (total > 0)
        if unit == "hours":
            share = (delivered.loc[share_valid, column] / 24) / delivered.loc[share_valid, "total_days"]
        else:
            share = delivered.loc[share_valid, column] / delivered.loc[share_valid, "total_days"]

        delays = delivered["delay_days"]
        late_mask = valid & delays.notna() & (delays > 0)
        ontime_mask = valid & delays.notna() & (delays <= 0)
        late_median = delivered.loc[late_mask, column].median()
        ontime_median = delivered.loc[ontime_mask, column].median()
        ratio = (
            round(float(late_median) / float(ontime_median), 2)
            if late_median is not None and ontime_median not in (None, 0)
            else None
        )

        stages.append(
            {
                "stage": key,
                "label": label,
                "unit": unit,
                "orders": int(valid.sum()),
                "median": _round(median, 2),
                "p90": _round(p90, 2),
                "median_share": _round(share.median(), 4) if len(share) else None,
                "late_orders": int(late_mask.sum()),
                "ontime_orders": int(ontime_mask.sum()),
                "late_median": _round(late_median, 2),
                "ontime_median": _round(ontime_median, 2),
                "late_vs_ontime": ratio,
            }
        )

    comparison = next((row for row in stages if row["stage"] == "transit"), stages[-1])
    return {
        "sample_orders": int(total_valid.sum()),
        "total_median_days": _round(total.median(), 2),
        "total_p90_days": _round(total.quantile(0.9), 2),
        "stages": stages,
        "late_vs_ontime": {
            "stage": comparison["stage"],
            "label": comparison["label"],
            "late_median": comparison["late_median"],
            "ontime_median": comparison["ontime_median"],
            "ratio": comparison["late_vs_ontime"],
        },
        "note": (
            "阶段耗时来自订单时间戳；中位数对长尾更稳健。延迟订单与准时订单的分段对比"
            "用于定位延迟主要拉长在哪一段，不代表因果。"
        ),
    }


def _review_response(orders: pd.DataFrame) -> dict:
    """评价从创建到提交的时延，作为客户反馈链路的响应性指标。"""
    frame = orders[orders["review_score"].notna() & orders["review_response_hours"].notna()]
    frame = frame[frame["review_response_hours"] >= 0]
    if frame.empty:
        return {
            "answered_orders": 0,
            "median_hours": None,
            "p90_hours": None,
            "within_24h_rate": None,
            "within_48h_rate": None,
            "by_score": [],
            "low_vs_high": None,
        }

    hours = frame["review_response_hours"]
    low = frame[frame["review_score"] <= 2]["review_response_hours"]
    high = frame[frame["review_score"] >= 4]["review_response_hours"]
    by_score = []
    for score in (1, 2, 3, 4, 5):
        subset = frame[frame["review_score"].eq(score)]["review_response_hours"]
        by_score.append(
            {
                "score": score,
                "orders": int(len(subset)),
                "median_hours": _round(subset.median(), 2) if len(subset) else None,
            }
        )

    return {
        "answered_orders": int(len(frame)),
        "median_hours": _round(hours.median(), 2),
        "p90_hours": _round(hours.quantile(0.9), 2),
        "within_24h_rate": _ratio((hours <= 24).sum(), len(hours)),
        "within_48h_rate": _ratio((hours <= 48).sum(), len(hours)),
        "by_score": by_score,
        "low_vs_high": {
            "low_median_hours": _round(low.median(), 2) if len(low) else None,
            "high_median_hours": _round(high.median(), 2) if len(high) else None,
            "ratio": round(float(low.median()) / float(high.median()), 2)
            if len(low) and len(high) and high.median() not in (None, 0)
            else None,
        },
        "note": (
            "评价时延按 review_answer_timestamp - review_creation_date 计算；"
            "反映客户提交评价的快慢，不等同于客服人工响应时长。"
        ),
    }


def _association(orders: pd.DataFrame) -> dict:
    """延迟交付与差评的 2×2 关联检验（卡方 + Cramér's V + 优势比）。"""
    frame = orders[_delivered_with_dates(orders) & orders["review_score"].notna()]
    if frame.empty:
        return {"test": "chi_square", "n": 0, "chi2": None, "p_value": None}

    late = frame["delay_days"] > 0
    low = frame["review_score"] <= 2
    a = int((late & low).sum())
    b = int((late & ~low).sum())
    c = int((~late & low).sum())
    d = int((~late & ~low).sum())
    n = a + b + c + d
    denominator = (a + b) * (c + d) * (a + c) * (b + d)
    chi2 = n * (a * d - b * c) ** 2 / denominator if denominator else None
    # 2×2 表自由度为 1，卡方生存函数可用 erfc 精确计算，避免引入 scipy。
    p_value = math.erfc(math.sqrt(chi2 / 2)) if chi2 is not None else None
    cramers_v = math.sqrt(chi2 / n) if chi2 is not None and n else None

    odds_ratio = None
    ci_low = None
    ci_high = None
    if b and c:
        odds_ratio = (a * d) / (b * c)
        standard_error = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
        log_or = math.log(odds_ratio)
        ci_low = math.exp(log_or - 1.96 * standard_error)
        ci_high = math.exp(log_or + 1.96 * standard_error)

    late_rate = _ratio(a, a + b)
    ontime_rate = _ratio(c, c + d)
    return {
        "test": "chi_square",
        "n": n,
        "cells": {"late_low": a, "late_other": b, "ontime_low": c, "ontime_other": d},
        "late_low_score_rate": late_rate,
        "ontime_low_score_rate": ontime_rate,
        "chi2": _round(chi2, 4),
        "p_value": _round(p_value, 6),
        "cramers_v": _round(cramers_v, 4),
        "odds_ratio": _round(odds_ratio, 3),
        "odds_ratio_ci95": [_round(ci_low, 3), _round(ci_high, 3)] if ci_low is not None else None,
        "significant": bool(p_value is not None and p_value < 0.05),
        "note": (
            "2×2 卡方检验（自由度 1），p 值由卡方生存函数计算；"
            "Cramér's V 衡量关联强度；优势比表示延迟订单差评几率相对准时订单的倍数。"
            "检验只说明关联显著，不证明因果。"
        ),
    }


def _monthly(orders: pd.DataFrame) -> tuple[list[dict], dict]:
    months_with_data = orders["purchase_month"].dropna()
    if months_with_data.empty:
        return [], {}
    start = months_with_data.min()
    end = months_with_data.max()
    month_index = pd.period_range(start=start, end=end, freq="M").astype(str)
    rows = []
    for month in month_index:
        frame = orders[orders["purchase_month"] == month]
        delivered = frame[_delivered_with_dates(frame)]
        reviewed = delivered[delivered["review_score"].notna()]
        scores = reviewed["review_score"]
        delays = delivered["delay_days"]
        rows.append(
            {
                "month": month,
                "orders": int(len(frame)),
                "delivered": int(frame["order_status"].eq("delivered").sum()),
                "canceled": int(frame["order_status"].eq("canceled").sum()),
                "reviewed_orders": int(len(reviewed)),
                "avg_review_score": _round(scores.mean(), 3) if len(scores) else None,
                "low_score_rate": _ratio((scores <= 2).sum(), len(scores)) if len(scores) else None,
                "late_orders": int((delays > 0).sum()) if len(delays) else 0,
                "late_rate": _ratio((delays > 0).sum(), len(delays)) if len(delays) else None,
                "is_partial": not (COMPLETE_MONTH_START <= month <= COMPLETE_MONTH_END),
            }
        )

    complete = [row for row in rows if not row["is_partial"] and row["orders"] > 0]
    if not complete:
        return rows, {}
    mean_orders = sum(row["orders"] for row in complete) / len(complete)
    peak = max(complete, key=lambda row: row["orders"])
    trough = min(complete, key=lambda row: row["orders"])
    return rows, {
        "complete_months": len(complete),
        "complete_month_range": {
            "start": COMPLETE_MONTH_START,
            "end": COMPLETE_MONTH_END,
        },
        "average_orders": round(mean_orders, 1),
        "peak": peak,
        "trough": trough,
        "peak_vs_average": round(peak["orders"] / mean_orders, 2) if mean_orders else None,
    }


def _categories(orders: pd.DataFrame, prepared: PreparedData, overview: dict) -> tuple[list[dict], list[dict]]:
    item_agg = prepared.item_categories.groupby("category_label", as_index=False).agg(
        item_count=("item_count", "sum"),
        gmv=("gmv", "sum"),
    )
    item_map = {
        str(row["category_label"]): row for _, row in item_agg.iterrows()
    }

    rows = []
    for category, frame in orders.groupby("primary_category", dropna=False):
        category = "unknown" if pd.isna(category) else str(category)
        delivered = frame[_delivered_with_dates(frame)]
        reviewed = delivered[delivered["review_score"].notna()]
        scores = reviewed["review_score"]
        delays = delivered["delay_days"]
        item = item_map.get(category)
        low_score_rate = _ratio((scores <= 2).sum(), len(scores)) if len(scores) else None
        rows.append(
            {
                "category": category,
                "display_label": _display_category(category),
                "category_group": service_mapping.category_group(category),
                "orders": int(len(frame)),
                "share_of_orders": _ratio(len(frame), overview["orders"]),
                "delivered": int(frame["order_status"].eq("delivered").sum()),
                "canceled": int(frame["order_status"].eq("canceled").sum()),
                "cancel_rate": _ratio(frame["order_status"].eq("canceled").sum(), len(frame)),
                "reviewed_orders": int(len(reviewed)),
                "avg_review_score": _round(scores.mean(), 3) if len(scores) else None,
                "low_score_rate": low_score_rate,
                "low_score_orders_est": round(len(frame) * low_score_rate)
                if low_score_rate is not None else None,
                "five_star_rate": _ratio((scores == 5).sum(), len(scores)) if len(scores) else None,
                "delivered_with_dates": int(len(delivered)),
                "late_orders": int((delays > 0).sum()) if len(delays) else 0,
                "late_rate": _ratio((delays > 0).sum(), len(delays)) if len(delays) else None,
                "item_count": int(item["item_count"]) if item is not None else 0,
                "gmv": round(float(item["gmv"]), 2) if item is not None else 0.0,
            }
        )
    rows.sort(key=lambda row: (-row["orders"], row["category"]))
    priority = [
        row
        for row in rows
        if row["orders"] >= MIN_PRIORITY_ORDERS
        and row["reviewed_orders"] >= MIN_PRIORITY_REVIEWS
        and row["low_score_rate"] is not None
    ]
    priority.sort(key=lambda row: (-(row["low_score_orders_est"] or 0), -row["orders"]))
    return rows, priority[:8]


def _category_groups(
    orders: pd.DataFrame, prepared: PreparedData, overview: dict
) -> tuple[list[dict], list[dict]]:
    """把原始品类聚合成本系统使用的商品分组，减少长尾品类噪声。"""
    items = prepared.item_categories.copy()
    items["category_group"] = items["category_label"].map(service_mapping.category_group)
    item_agg = items.groupby("category_group", as_index=False).agg(
        item_count=("item_count", "sum"),
        gmv=("gmv", "sum"),
    )
    item_map = {str(row["category_group"]): row for _, row in item_agg.iterrows()}

    groups = orders["primary_category"].map(service_mapping.category_group).fillna("其他")
    rows = []
    for group in service_mapping.CATEGORY_GROUP_ORDER:
        frame = orders[groups == group]
        if frame.empty:
            continue
        delivered = frame[_delivered_with_dates(frame)]
        reviewed = delivered[delivered["review_score"].notna()]
        scores = reviewed["review_score"]
        delays = delivered["delay_days"]
        item = item_map.get(group)
        low_score_rate = _ratio((scores <= 2).sum(), len(scores)) if len(scores) else None
        top_counts = frame["primary_category"].value_counts()
        top_category = str(top_counts.index[0]) if len(top_counts) else "unknown"
        rows.append(
            {
                "group": group,
                "display_label": group,
                "orders": int(len(frame)),
                "share_of_orders": _ratio(len(frame), overview["orders"]),
                "delivered": int(frame["order_status"].eq("delivered").sum()),
                "canceled": int(frame["order_status"].eq("canceled").sum()),
                "cancel_rate": _ratio(frame["order_status"].eq("canceled").sum(), len(frame)),
                "reviewed_orders": int(len(reviewed)),
                "avg_review_score": _round(scores.mean(), 3) if len(scores) else None,
                "low_score_rate": low_score_rate,
                "low_score_orders_est": round(len(frame) * low_score_rate)
                if low_score_rate is not None else None,
                "five_star_rate": _ratio((scores == 5).sum(), len(scores)) if len(scores) else None,
                "late_orders": int((delays > 0).sum()) if len(delays) else 0,
                "late_rate": _ratio((delays > 0).sum(), len(delays)) if len(delays) else None,
                "item_count": int(item["item_count"]) if item is not None else 0,
                "gmv": round(float(item["gmv"]), 2) if item is not None else 0.0,
                "top_category": top_category,
                "top_category_label": _display_category(top_category),
            }
        )
    rows.sort(key=lambda row: (-(row["low_score_orders_est"] or 0), -row["orders"]))
    priority = [
        row
        for row in rows
        if row["orders"] >= MIN_PRIORITY_ORDERS
        and row["reviewed_orders"] >= MIN_PRIORITY_REVIEWS
        and row["low_score_rate"] is not None
    ]
    return rows, priority[:8]


def _payment_types(orders: pd.DataFrame) -> list[dict]:
    frame = orders[orders["payment_type"].notna()]
    if frame.empty:
        return []
    total = len(frame)
    rows = []
    for payment_type, group in frame.groupby("payment_type"):
        rows.append(
            {
                "payment_type": str(payment_type),
                "orders": int(len(group)),
                "order_share": _ratio(len(group), total),
                "payment_value": round(float(group["primary_payment_value"].sum()), 2),
                "avg_installments": _round(group["payment_installments"].mean(), 2),
                "installment_over_1_rate": _ratio(
                    (group["payment_installments"] > 1).sum(), len(group)
                ),
            }
        )
    rows.sort(key=lambda row: (-row["orders"], row["payment_type"]))
    return rows


def _states(orders: pd.DataFrame) -> tuple[list[dict], list[dict]]:
    frame = orders[orders["customer_state"].notna()]
    if frame.empty:
        return [], []
    total = len(frame)
    rows = []
    for state, group in frame.groupby("customer_state"):
        delivered = group[_delivered_with_dates(group)]
        reviewed = delivered[delivered["review_score"].notna()]
        scores = reviewed["review_score"]
        delays = delivered["delay_days"]
        rows.append(
            {
                "state": str(state),
                "orders": int(len(group)),
                "order_share": _ratio(len(group), total),
                "avg_review_score": _round(scores.mean(), 3) if len(scores) else None,
                "low_score_rate": _ratio((scores <= 2).sum(), len(scores)) if len(scores) else None,
                "late_orders": int((delays > 0).sum()) if len(delays) else 0,
                "late_rate": _ratio((delays > 0).sum(), len(delays)) if len(delays) else None,
            }
        )
    rows.sort(key=lambda row: (-row["orders"], row["state"]))
    worst = [
        row for row in rows
        if row["orders"] >= MIN_STATE_ORDERS and row["late_rate"] is not None
    ]
    worst.sort(key=lambda row: (-row["late_rate"], -row["orders"]))
    return rows[:10], worst[:5]


def _recommendations(
    overview: dict,
    delay_impact: dict,
    priority_groups: list[dict],
    monthly_summary: dict,
    states_worst: list[dict],
    service_events: list[dict],
    fulfillment: dict,
    association: dict,
) -> list[str]:
    recommendations: list[str] = []

    severe = next(
        (row for row in delay_impact.get("buckets", []) if row["bucket"] == "延迟 15 天以上"),
        None,
    )
    ontime = next(
        (row for row in delay_impact.get("buckets", []) if row["bucket"] == "准时或提前"),
        None,
    )
    if severe and ontime and severe.get("low_score_rate") is not None and ontime.get("low_score_rate") is not None:
        ratio = (
            severe["low_score_rate"] / ontime["low_score_rate"]
            if ontime["low_score_rate"] else None
        )
        ratio_text = f"，约为准时订单的 {ratio:.1f} 倍" if ratio else ""
        recommendations.append(
            f"交付延迟与差评高度相关：延迟 15 天以上订单的差评率为 "
            f"{severe['low_score_rate'] * 100:.1f}%，准时/提前订单为 "
            f"{ontime['low_score_rate'] * 100:.1f}%{ratio_text}。建议在预计送达日前 1-2 天"
            "主动推送物流进度，并对超期 8 天以上订单自动升级人工跟进。"
        )

    comparison = fulfillment.get("late_vs_ontime") or {}
    if comparison.get("ratio") and comparison.get("late_median") is not None:
        unit = "天" if comparison.get("stage") == "transit" else "小时"
        recommendations.append(
            f"履约阶段拆解显示，延迟主要拉长在“{comparison.get('label')}”：延迟订单该阶段"
            f"中位耗时 {comparison['late_median']:.2f} {unit}，准时订单为 "
            f"{comparison.get('ontime_median'):.2f} {unit}，约为 {comparison['ratio']:.2f} 倍。"
            "建议把物流查询路由与承运商交接、运输节点数据打通，按阶段而非只按总时长判断是否升级人工。"
        )

    if association.get("significant") and association.get("odds_ratio"):
        odds = association.get("odds_ratio_ci95") or [None, None]
        p_value = association.get("p_value")
        p_text = "p<0.001" if p_value is not None and p_value < 0.001 else f"p={p_value}"
        recommendations.append(
            f"延迟与差评的关联在统计上显著（卡方 {p_text}，"
            f"Cramér's V={association.get('cramers_v')}）：延迟订单差评优势比 "
            f"{association['odds_ratio']}（95% CI {odds[0]}–{odds[1]}）。"
            "说明延迟是差评的高风险信号，但仍需结合品类、卖家等因素做进一步归因。"
        )

    if priority_groups:
        names = "、".join(row["display_label"] for row in priority_groups[:2])
        estimates = "、".join(
            f"{row['display_label']}约 {row['low_score_orders_est']:,.0f} 单"
            for row in priority_groups[:2]
        )
        recommendations.append(
            f"按系统商品分组估算，{names} 是差评订单最集中的分组（{estimates}）。"
            "建议优先补充这些分组的 FAQ（尺寸、材质、适配型号）并配置更严格的转人工规则。"
        )

    intents = {row["category"]: row for row in service_events}
    logistics = intents.get("物流查询")
    manual = intents.get("人工处理工单")
    if logistics and manual and logistics.get("signal_orders") is not None:
        recommendations.append(
            "映射到本系统 7 类工单后，物流查询关联 "
            f"{logistics['signal_orders']} 单延迟订单，人工处理工单关联 "
            f"{manual['signal_orders']} 单严重延迟且差评订单。"
            "建议按这些信号配置路由阈值；发票问题因数据源不含发票字段，继续沿用现有 FAQ 和人工流程。"
        )

    peak = monthly_summary.get("peak")
    if peak:
        recommendations.append(
            f"{peak['month']} 订单量为 {peak['orders']} 单，是完整月份均值的 "
            f"{monthly_summary.get('peak_vs_average', 0):.1f} 倍，属于明显旺季。"
            "建议提前 4-6 周扩容坐席与知识库，并将物流查询、退款进度做成自助查询入口。"
        )

    if overview.get("low_score_rate") is not None:
        recommendations.append(
            f"全部评价中 1 星占 {overview.get('one_star_rate', 0) * 100:.1f}% 左右，"
            f"2 星及以下占 {overview['low_score_rate'] * 100:.1f}%。"
            "建议对评分 ≤ 2 的订单自动打标并进入人工回访队列，避免差评订单被自动流程遗漏。"
        )

    if states_worst:
        worst = states_worst[0]
        recommendations.append(
            f"高延迟区域的延迟交付率为 {worst['late_rate'] * 100:.1f}%"
            f"（样本 {worst['orders']} 单），高于整体 {overview.get('late_rate', 0) * 100:.1f}%。"
            "建议按区域配置物流时效话术，并对该区域订单优先展示预计送达说明；"
            "原始州名仅保留在数据附录中，不进入客服运营口径。"
        )

    if not recommendations:
        recommendations.append("样本量不足，暂无法生成稳定建议；请检查原始数据是否完整。")
    return recommendations


def _json_safe(value):
    """递归转换为 json.dumps(allow_nan=False) 可接受的标准类型。"""
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if hasattr(value, "item"):
        return value.item()
    return value


def compute_insights(
    prepared: PreparedData,
    manifest: dict,
    *,
    generated_at: str | None = None,
    git_commit: str | None = None,
) -> dict:
    """计算全部指标并返回可写入 insights.json 的字典。"""
    orders = prepared.orders
    overview = _overview(orders, prepared)
    one_star = (
        prepared.reviews["review_score"].eq(1).sum() / len(prepared.reviews)
        if len(prepared.reviews) else 0.0
    )
    overview["one_star_rate"] = round(float(one_star), 4)

    delay_impact = _delay_impact(orders)
    fulfillment = _fulfillment_stages(orders)
    review_response = _review_response(orders)
    association = _association(orders)
    monthly, monthly_summary = _monthly(orders)
    categories, priority = _categories(orders, prepared, overview)
    category_groups, priority_groups = _category_groups(orders, prepared, overview)
    service_events = events.build_service_events(orders)
    raw_categories = sorted(
        {str(value) for value in prepared.item_categories["category_label"].dropna().unique()}
    )
    unmapped_categories = service_mapping.unmapped_categories(raw_categories)
    payment_types = _payment_types(orders)
    states_top, states_worst = _states(orders)
    recommendations = _recommendations(
        overview, delay_impact, priority_groups, monthly_summary, states_worst,
        service_events["rows"], fulfillment, association,
    )

    generated_at = generated_at or datetime.now(timezone.utc).replace(
        microsecond=0
    ).isoformat().replace("+00:00", "Z")
    source = {
        "dataset": manifest.get("dataset", dataset.DATASET),
        "retrieved_at": manifest.get("retrieved_at"),
        "totals": manifest.get("totals", {}),
        "files": [
            {
                "name": item.get("name"),
                "table": item.get("table"),
                "description": item.get("description"),
                "url": item.get("url"),
                "download_url": item.get("download_url", item.get("url")),
                "rows": item.get("rows"),
                "bytes": item.get("bytes"),
                "sha256": item.get("sha256"),
            }
            for item in manifest.get("files", [])
        ],
        "processing": {
            "module": "analysis",
            "module_version": ANALYSIS_VERSION,
            "script": "scripts/build_market_insights.py",
            "generated_at": generated_at,
            "git_commit": git_commit or "",
        },
    }

    payload = {
        "schema_version": dataset.SCHEMA_VERSION,
        "generated_at": generated_at,
        "period": prepared.quality.get("date_range"),
        "source": source,
        "overview": overview,
        "delay_impact": delay_impact,
        "association": association,
        "fulfillment_stages": fulfillment,
        "review_response": review_response,
        "monthly": monthly,
        "monthly_summary": monthly_summary,
        "categories": categories,
        "priority_categories": priority,
        "category_groups": category_groups,
        "priority_category_groups": priority_groups,
        "service_events": service_events,
        "payment_types": payment_types,
        "states": states_top,
        "worst_late_states": states_worst,
        "recommendations": recommendations,
        "system_alignment": {
            "ticket_categories": list(service_mapping.SYSTEM_TICKET_CATEGORIES),
            "order_status_map": dict(service_mapping.OLIST_TO_SYSTEM_STATUS),
            "category_group_order": list(service_mapping.CATEGORY_GROUP_ORDER),
            "category_operations": dict(service_mapping.CATEGORY_OPERATIONS),
            "raw_category_count": len(raw_categories),
            "unmapped_categories": unmapped_categories,
            "note": (
                "外部订单事件只映射为本系统 7 类工单的关联事件；"
                "service_events.rows[].signal_orders 是关联订单数，"
                "service_events.linked_events 是关联事件数，都不是系统实际工单量。"
            ),
        },
        "definitions": {
            "low_score": "评价分 ≤ 2 分",
            "five_star": "评价分 = 5 分",
            "late_delivery": "签收日期晚于预计送达日期",
            "severe_late": "延迟 ≥ 8 天",
            "primary_category": "订单内商品总价（价格 + 运费）最高的品类",
            "review_dedupe": "同一订单多条评价保留评价时间最新的一条",
            "complete_months": f"{COMPLETE_MONTH_START} 至 {COMPLETE_MONTH_END}",
            "delay_days": "签收日期减预计送达日期，负数表示提前",
            "fulfillment_approval": "下单到付款审批的耗时（小时）",
            "fulfillment_handoff": "付款审批到卖家交运的耗时（小时）",
            "fulfillment_transit": "交运到客户签收的耗时（天）",
            "stage_negative": "时间戳倒挂导致耗时 < 0 的订单按缺失处理，计入数据质量",
            "review_response": "评价创建到提交的耗时（小时），反映客户反馈响应性，不等同于人工客服响应时长",
            "association_test": "延迟交付与差评的 2×2 卡方检验，附 Cramér's V 和优势比 95% 置信区间",
            "gmv": "全部订单的商品价格 + 运费合计，包含取消订单",
            "system_order_status": "Olist 状态映射为本系统订单状态：待发货 / 运输中 / 已完成 / 已取消",
            "category_groups": "原始品类按系统商品分组聚合；未命中品类归入“其他”",
            "service_events": (
                "外部订单事件展开为本系统的工单分类、订单状态、售后类型、处理角色和"
                "转人工标记；同一订单可命中多个分类，不等同于实际工单量"
            ),
            "invoice_gap": "Olist 数据不含发票字段，发票问题不提供估算",
        },
        "quality": prepared.quality,
    }
    return _json_safe(payload)
