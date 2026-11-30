"""把 Olist 原始 CSV 清洗、关联成可分析的数据集。

分析口径（与报告一致）：
  - 评价去重：同一订单有多条评价时，保留评价时间最新的一条。
  - 订单品类：按订单内各品类商品总价（price + freight）最高的品类作为主品类。
  - 交付延迟：签收日期（只取日期）晚于预计送达日期才算延迟；提前为负数。
  - 严重延迟：延迟 >= 8 天。
  - 月度趋势：2017-01 至 2018-08 为完整月份；2016 年和 2018-09/10 只作为边界数据。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from analysis import dataset

DATE_COLUMNS = (
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
)

REVIEW_DATE_COLUMNS = ("review_creation_date", "review_answer_timestamp")

COMPLETE_MONTH_START = "2017-01"
COMPLETE_MONTH_END = "2018-08"


@dataclass
class PreparedData:
    """清洗后的数据集合；供 metrics 计算，不直接暴露给 Web 请求。"""

    orders: pd.DataFrame
    item_categories: pd.DataFrame
    payments: pd.DataFrame
    reviews: pd.DataFrame
    products: pd.DataFrame
    customers: pd.DataFrame
    quality: dict


def _read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path)


def _parse_dates(frame: pd.DataFrame, columns: tuple[str, ...]) -> pd.DataFrame:
    for column in columns:
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], errors="coerce")
    return frame


def _deduplicate(frame: pd.DataFrame, key: str, sort_columns: list[str]) -> tuple[pd.DataFrame, int]:
    """按 key 去重，保留 sort_columns 排序后的最后一条。"""
    before = len(frame)
    existing = [column for column in sort_columns if column in frame.columns]
    if existing:
        frame = frame.sort_values(existing, na_position="first")
    frame = frame.drop_duplicates(subset=key, keep="last")
    return frame, before - len(frame)


def load_and_prepare(data_dir: str | Path | None = None) -> PreparedData:
    """读取 7 个原始 CSV 并返回清洗后的数据集合。"""
    data_dir = Path(data_dir or dataset.default_data_dir())
    raw = dataset.raw_dir(data_dir)
    missing = [spec["name"] for spec in dataset.FILE_SPECS if not (raw / spec["name"]).is_file()]
    if missing:
        raise FileNotFoundError(
            "缺少原始数据文件：" + "、".join(missing) + "；请先运行 scripts/fetch_market_data.py"
        )

    orders = _read_csv(raw / "olist_orders_dataset.csv")
    reviews = _read_csv(raw / "olist_order_reviews_dataset.csv")
    items = _read_csv(raw / "olist_order_items_dataset.csv")
    products = _read_csv(raw / "olist_products_dataset.csv")
    translation = _read_csv(raw / "product_category_name_translation.csv")
    customers = _read_csv(raw / "olist_customers_dataset.csv")
    payments = _read_csv(raw / "olist_order_payments_dataset.csv")

    _parse_dates(orders, DATE_COLUMNS)
    _parse_dates(reviews, REVIEW_DATE_COLUMNS)
    reviews["review_score"] = pd.to_numeric(reviews["review_score"], errors="coerce")
    items["price"] = pd.to_numeric(items["price"], errors="coerce").fillna(0.0)
    items["freight_value"] = pd.to_numeric(items["freight_value"], errors="coerce").fillna(0.0)
    payments["payment_value"] = pd.to_numeric(payments["payment_value"], errors="coerce").fillna(0.0)
    payments["payment_installments"] = (
        pd.to_numeric(payments["payment_installments"], errors="coerce").fillna(0).astype(int)
    )

    # 维度表去重，避免一对多关联把订单行数放大。
    orders, order_duplicates = _deduplicate(orders, "order_id", ["order_purchase_timestamp"])
    customers, customer_duplicates = _deduplicate(customers, "customer_id", ["customer_id"])
    products, product_duplicates = _deduplicate(products, "product_id", ["product_id"])
    translation, translation_duplicates = _deduplicate(
        translation, "product_category_name", ["product_category_name"]
    )

    reviews, review_duplicates = _deduplicate(
        reviews,
        "order_id",
        ["review_creation_date", "review_answer_timestamp", "review_id"],
    )

    # ---- 商品品类 ----
    item_cat = items.merge(
        products[["product_id", "product_category_name"]],
        on="product_id",
        how="left",
    )
    item_cat = item_cat.merge(translation, on="product_category_name", how="left")
    item_cat["category_label"] = (
        item_cat["product_category_name_english"]
        .fillna(item_cat["product_category_name"])
        .fillna("unknown")
    )
    item_cat["gmv"] = item_cat["price"] + item_cat["freight_value"]

    item_categories = (
        item_cat.groupby(["order_id", "category_label"], as_index=False)
        .agg(item_count=("order_item_id", "count"), gmv=("gmv", "sum"))
    )

    # 主品类：订单内总价最高的品类；并列时按品类名排序，保证可重复。
    ranked = item_categories.sort_values(
        ["order_id", "gmv", "category_label"], ascending=[True, False, True]
    )
    primary_category = ranked.drop_duplicates("order_id", keep="first")[
        ["order_id", "category_label"]
    ].rename(columns={"category_label": "primary_category"})

    item_summary = (
        item_cat.groupby("order_id", as_index=False)
        .agg(
            item_count=("order_item_id", "count"),
            item_gmv=("gmv", "sum"),
            price_total=("price", "sum"),
            freight_total=("freight_value", "sum"),
        )
    )

    # ---- 支付：订单主支付方式取金额最大的一笔 ----
    ranked_payments = payments.sort_values(
        ["order_id", "payment_value", "payment_sequential"],
        ascending=[True, False, True],
    )
    primary_payment = ranked_payments.drop_duplicates("order_id", keep="first")[
        ["order_id", "payment_type", "payment_installments", "payment_value"]
    ].rename(columns={"payment_value": "primary_payment_value"})

    # ---- 客户州 ----
    customer_state = customers[["customer_id", "customer_state", "customer_city"]]

    # ---- 订单宽表 ----
    orders = orders.merge(customer_state, on="customer_id", how="left")
    orders = orders.merge(
        reviews[["order_id", "review_score", "review_creation_date", "review_answer_timestamp"]],
        on="order_id",
        how="left",
    )
    orders = orders.merge(primary_category, on="order_id", how="left")
    orders = orders.merge(item_summary, on="order_id", how="left")
    orders = orders.merge(primary_payment, on="order_id", how="left")
    orders["primary_category"] = orders["primary_category"].fillna("unknown")
    orders["item_count"] = orders["item_count"].fillna(0).astype(int)
    orders["item_gmv"] = orders["item_gmv"].fillna(0.0)

    delivered_with_dates = (
        orders["order_status"].eq("delivered")
        & orders["order_delivered_customer_date"].notna()
        & orders["order_estimated_delivery_date"].notna()
    )
    delay_days = (
        orders["order_delivered_customer_date"].dt.normalize()
        - orders["order_estimated_delivery_date"].dt.normalize()
    ).dt.days
    orders["delay_days"] = delay_days.where(delivered_with_dates)
    orders["is_late"] = (orders["delay_days"] > 0).where(delivered_with_dates, False)
    orders["is_severe_late"] = (orders["delay_days"] >= 8).where(delivered_with_dates, False)
    orders["purchase_month"] = orders["order_purchase_timestamp"].dt.strftime("%Y-%m")

    # ---- 履约阶段耗时 ----
    # 审批、交接、运输三段来自源数据时间戳；负数表示时间倒挂，按缺失处理并计入质量报告。
    orders["approval_hours"] = (
        orders["order_approved_at"] - orders["order_purchase_timestamp"]
    ).dt.total_seconds() / 3600
    orders["handoff_hours"] = (
        orders["order_delivered_carrier_date"] - orders["order_approved_at"]
    ).dt.total_seconds() / 3600
    orders["transit_days"] = (
        orders["order_delivered_customer_date"] - orders["order_delivered_carrier_date"]
    ).dt.total_seconds() / 86400
    orders["total_days"] = (
        orders["order_delivered_customer_date"] - orders["order_purchase_timestamp"]
    ).dt.total_seconds() / 86400
    orders["review_response_hours"] = (
        orders["review_answer_timestamp"] - orders["review_creation_date"]
    ).dt.total_seconds() / 3600

    customers_without_category = int(products["product_category_name"].isna().sum())
    quality = {
        "order_rows": int(len(orders)),
        "review_rows_raw": int(len(reviews) + review_duplicates),
        "review_rows_after_dedupe": int(len(reviews)),
        "review_duplicates_removed": int(review_duplicates),
        "order_duplicates_removed": int(order_duplicates),
        "customer_duplicates_removed": int(customer_duplicates),
        "product_duplicates_removed": int(product_duplicates),
        "translation_duplicates_removed": int(translation_duplicates),
        "products_missing_category": customers_without_category,
        "orders_without_items": int(len(orders) - orders["item_count"].gt(0).sum()),
        "delivered_missing_delivery_date": int(
            (orders["order_status"].eq("delivered")
             & orders["order_delivered_customer_date"].isna()).sum()
        ),
        "negative_stage_durations": {
            "approval_hours": int((orders["approval_hours"] < 0).sum()),
            "handoff_hours": int((orders["handoff_hours"] < 0).sum()),
            "transit_days": int((orders["transit_days"] < 0).sum()),
        },
        "delivered_missing_carrier_date": int(
            (orders["order_status"].eq("delivered")
             & orders["order_delivered_carrier_date"].isna()).sum()
        ),
        "review_response_negative": int((orders["review_response_hours"] < 0).sum()),
        "unknown_category_orders": int(orders["primary_category"].eq("unknown").sum()),
        "review_coverage": round(
            float(orders["review_score"].notna().mean()) if len(orders) else 0.0, 4
        ),
        "date_range": {
            "start": orders["order_purchase_timestamp"].min().strftime("%Y-%m-%d")
            if orders["order_purchase_timestamp"].notna().any() else None,
            "end": orders["order_purchase_timestamp"].max().strftime("%Y-%m-%d")
            if orders["order_purchase_timestamp"].notna().any() else None,
        },
    }

    return PreparedData(
        orders=orders,
        item_categories=item_categories,
        payments=payments,
        reviews=reviews,
        products=products,
        customers=customers,
        quality=quality,
    )
