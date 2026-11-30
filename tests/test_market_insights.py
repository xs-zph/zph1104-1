"""数据分析模块回归测试：ETL、指标、报告、运行时读取和产物一致性。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from analysis import dataset, metrics, report, service_mapping
from analysis.etl import load_and_prepare
from app import auth, main
from app import insights as runtime_insights

ROOT = Path(__file__).resolve().parent.parent


def _write_fixture(root: Path) -> None:
    raw = root / "raw"
    raw.mkdir(parents=True, exist_ok=True)

    pd.DataFrame(
        [
            ["o1", "c1", "delivered", "2017-01-05 10:00:00", "2017-01-05 11:00:00", "2017-01-06 10:00:00", "2017-01-10 10:00:00", "2017-01-12 00:00:00"],
            ["o2", "c2", "delivered", "2017-02-01 10:00:00", "2017-02-01 11:00:00", "2017-02-02 10:00:00", "2017-02-10 10:00:00", "2017-02-05 00:00:00"],
            ["o3", "c3", "delivered", "2017-02-10 10:00:00", "2017-02-10 11:00:00", "2017-02-11 10:00:00", "2017-02-20 10:00:00", "2017-02-10 00:00:00"],
            ["o4", "c4", "canceled", "2017-03-01 10:00:00", "2017-03-01 11:00:00", None, None, "2017-03-10 00:00:00"],
            ["o5", "c5", "delivered", "2017-03-01 12:00:00", "2017-03-01 13:00:00", "2017-03-02 10:00:00", "2017-03-02 10:00:00", "2017-03-03 00:00:00"],
            ["o6", "c6", "delivered", "2017-03-05 10:00:00", "2017-03-05 11:00:00", "2017-03-06 10:00:00", "2017-03-05 10:00:00", "2017-03-04 00:00:00"],
        ],
        columns=[
            "order_id", "customer_id", "order_status", "order_purchase_timestamp",
            "order_approved_at", "order_delivered_carrier_date",
            "order_delivered_customer_date", "order_estimated_delivery_date",
        ],
    ).to_csv(raw / "olist_orders_dataset.csv", index=False)

    pd.DataFrame(
        [
            ["r1", "o1", 5, None, None, "2017-01-11 00:00:00", "2017-01-11 10:00:00"],
            ["r2", "o2", 2, None, None, "2017-02-11 00:00:00", "2017-02-11 10:00:00"],
            ["r3a", "o3", 4, None, None, "2017-02-21 00:00:00", "2017-02-21 10:00:00"],
            ["r3b", "o3", 1, None, None, "2017-02-22 00:00:00", "2017-02-23 10:00:00"],
            ["r5", "o5", 4, None, None, "2017-03-03 00:00:00", "2017-03-03 10:00:00"],
        ],
        columns=[
            "review_id", "order_id", "review_score", "review_comment_title",
            "review_comment_message", "review_creation_date", "review_answer_timestamp",
        ],
    ).to_csv(raw / "olist_order_reviews_dataset.csv", index=False)

    pd.DataFrame(
        [
            ["o1", 1, "p1", "s1", "2017-01-07 00:00:00", 100.0, 10.0],
            ["o2", 1, "p2", "s1", "2017-02-03 00:00:00", 50.0, 5.0],
            ["o3", 1, "p1", "s1", "2017-02-12 00:00:00", 200.0, 0.0],
            ["o3", 2, "p2", "s1", "2017-02-12 00:00:00", 30.0, 0.0],
            ["o4", 1, "p2", "s1", "2017-03-02 00:00:00", 20.0, 0.0],
            ["o5", 1, "p1", "s1", "2017-03-02 00:00:00", 80.0, 0.0],
            ["o6", 1, "p2", "s1", "2017-03-06 00:00:00", 40.0, 0.0],
        ],
        columns=[
            "order_id", "order_item_id", "product_id", "seller_id",
            "shipping_limit_date", "price", "freight_value",
        ],
    ).to_csv(raw / "olist_order_items_dataset.csv", index=False)

    pd.DataFrame(
        [["p1", "cat_a"], ["p2", "cat_b"], ["p3", None]],
        columns=["product_id", "product_category_name"],
    ).to_csv(raw / "olist_products_dataset.csv", index=False)

    pd.DataFrame(
        [["cat_a", "category_a"], ["cat_b", "category_b"]],
        columns=["product_category_name", "product_category_name_english"],
    ).to_csv(raw / "product_category_name_translation.csv", index=False)

    pd.DataFrame(
        [
            ["c1", "u1", 1000, "sao paulo", "SP"],
            ["c2", "u2", 2000, "rio", "RJ"],
            ["c3", "u3", 3000, "sao paulo", "SP"],
            ["c4", "u4", 4000, "belo horizonte", "MG"],
            ["c5", "u5", 5000, "sao paulo", "SP"],
            ["c6", "u6", 6000, "salvador", "BA"],
        ],
        columns=["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"],
    ).to_csv(raw / "olist_customers_dataset.csv", index=False)

    pd.DataFrame(
        [
            ["o1", 1, "credit_card", 1, 110.0],
            ["o2", 1, "boleto", 1, 55.0],
            ["o3", 1, "credit_card", 3, 230.0],
            ["o4", 1, "voucher", 1, 20.0],
            ["o5", 1, "credit_card", 1, 80.0],
            ["o6", 1, "boleto", 1, 40.0],
        ],
        columns=["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"],
    ).to_csv(raw / "olist_order_payments_dataset.csv", index=False)


def _manifest() -> dict:
    return {
        "schema_version": 1,
        "dataset": dataset.DATASET,
        "retrieved_at": "2026-11-23T00:00:00Z",
        "files": [
            {
                "name": "olist_orders_dataset.csv",
                "table": "orders",
                "description": "orders",
                "url": dataset.source_url("olist_orders_dataset.csv"),
                "download_url": dataset.source_url("olist_orders_dataset.csv"),
                "rows": 6,
                "bytes": 1234,
                "sha256": "a" * 64,
            }
        ],
        "totals": {"files": 1, "rows": 6, "bytes": 1234},
    }


@pytest.fixture()
def fixture_data(tmp_path: Path):
    _write_fixture(tmp_path)
    return load_and_prepare(tmp_path)


def test_etl_deduplicates_reviews_and_derives_delay(fixture_data):
    orders = fixture_data.orders.set_index("order_id")
    assert fixture_data.quality["review_duplicates_removed"] == 1
    assert len(fixture_data.reviews) == 4
    assert orders.loc["o3", "review_score"] == 1
    assert orders.loc["o2", "delay_days"] == 5
    assert orders.loc["o3", "delay_days"] == 10
    assert orders.loc["o1", "delay_days"] == -2
    assert orders.loc["o3", "primary_category"] == "category_a"


def test_metrics_match_fixture_definition(fixture_data, monkeypatch):
    monkeypatch.setattr(metrics, "MIN_PRIORITY_ORDERS", 1)
    monkeypatch.setattr(metrics, "MIN_PRIORITY_REVIEWS", 1)
    monkeypatch.setattr(metrics, "MIN_STATE_ORDERS", 1)
    monkeypatch.setattr(
        service_mapping,
        "category_group",
        lambda category: {"category_a": "数码电子", "category_b": "家居生活"}.get(str(category), "其他"),
    )
    payload = metrics.compute_insights(fixture_data, _manifest())

    overview = payload["overview"]
    assert overview["orders"] == 6
    assert overview["delivered"] == 5
    assert overview["canceled"] == 1
    assert overview["reviewed_orders"] == 4
    assert overview["avg_review_score"] == 3.0
    assert overview["low_score_rate"] == 0.5
    assert overview["one_star_rate"] == 0.25
    assert overview["delivered_with_dates"] == 5
    assert overview["late_orders"] == 3
    assert overview["late_rate"] == 0.6
    assert overview["severe_late_orders"] == 1
    assert overview["severe_late_rate"] == 0.2
    assert overview["avg_delay_days"] == 2.6
    assert overview["item_rows"] == 7
    assert overview["gmv"] == 535.0
    assert overview["avg_order_value"] == 89.17

    buckets = {row["bucket"]: row for row in payload["delay_impact"]["buckets"]}
    assert buckets["准时或提前"]["orders"] == 2
    assert buckets["准时或提前"]["avg_review_score"] == 4.5
    assert buckets["延迟 4-7 天"]["orders"] == 1
    assert buckets["延迟 8-14 天"]["orders"] == 1
    assert payload["delay_impact"]["late_vs_ontime"]["late_low_score_rate"] == 1.0
    assert payload["delay_impact"]["late_vs_ontime"]["ontime_low_score_rate"] == 0.0
    assert payload["delay_impact"]["late_vs_ontime"]["low_score_rate_ratio"] is None

    monthly = {row["month"]: row for row in payload["monthly"]}
    assert monthly["2017-01"]["orders"] == 1
    assert monthly["2017-02"]["orders"] == 2
    assert monthly["2017-03"]["orders"] == 3
    assert payload["monthly_summary"]["peak"]["month"] == "2017-03"
    assert payload["monthly_summary"]["peak_vs_average"] == 1.5

    categories = {row["category"]: row for row in payload["categories"]}
    assert categories["category_a"]["orders"] == 3
    assert categories["category_a"]["low_score_rate"] == 0.3333
    assert categories["category_b"]["cancel_rate"] == 0.3333
    assert categories["category_b"]["late_rate"] == 1.0
    assert payload["priority_categories"][0]["category"] == "category_b"

    assert payload["overview"]["status_counts_system"] == {
        "待发货": 0,
        "运输中": 0,
        "已完成": 5,
        "已取消": 1,
        "其他": 0,
    }

    service_events = payload["service_events"]
    assert service_events["linked_events"] == 9
    assert service_events["unique_orders"] == 4
    intents = {row["category"]: row for row in service_events["rows"]}
    assert intents["物流查询"]["signal_orders"] == 3
    assert intents["物流查询"]["status_counts_system"]["已完成"] == 3
    assert intents["物流查询"]["handling_role"] == "客服坐席"
    assert intents["退货申请"]["signal_orders"] == 1
    assert intents["退货申请"]["after_sale_type"] == "return"
    assert intents["退货申请"]["after_sale_label"] == "退货申请"
    assert intents["商品咨询"]["signal_orders"] == 2
    assert {item["group"] for item in intents["商品咨询"]["top_product_groups"]} == {"数码电子", "家居生活"}
    assert intents["售后维修"]["signal_orders"] == 2
    assert intents["售后维修"]["after_sale_type"] == "repair"
    assert intents["发票问题"]["signal_orders"] is None
    assert intents["发票问题"]["priority"] == "待补充"
    assert intents["发票问题"]["status_counts_system"] == {
        "待发货": 0, "运输中": 0, "已完成": 0, "已取消": 0, "其他": 0,
    }
    assert intents["发票问题"]["samples"] == []
    assert intents["退款纠纷"]["signal_orders"] == 0
    assert intents["退款纠纷"]["after_sale_type"] == "refund"
    assert intents["退款纠纷"]["requires_human"] is True
    assert intents["人工处理工单"]["signal_orders"] == 1
    assert intents["人工处理工单"]["requires_human"] is True
    logistics_samples = intents["物流查询"]["samples"]
    assert [item["order_id"] for item in logistics_samples] == ["o2", "o3", "o6"]
    assert logistics_samples[0]["system_status"] == "已完成"
    assert logistics_samples[0]["delay_days"] == 5

    groups = {row["group"]: row for row in payload["category_groups"]}
    assert groups["数码电子"]["orders"] == 3
    assert groups["数码电子"]["low_score_rate"] == 0.3333
    assert groups["数码电子"]["late_rate"] == 0.3333
    assert groups["家居生活"]["orders"] == 3
    assert groups["家居生活"]["low_score_rate"] == 1.0
    assert groups["家居生活"]["cancel_rate"] == 0.3333
    assert groups["家居生活"]["late_rate"] == 1.0
    assert groups["家居生活"]["top_category"] == "category_b"
    assert payload["priority_category_groups"][0]["group"] == "家居生活"
    assert payload["system_alignment"]["ticket_categories"][0] == "物流查询"
    assert payload["system_alignment"]["order_status_map"]["delivered"] == "已完成"
    assert payload["system_alignment"]["raw_category_count"] == 2
    assert payload["system_alignment"]["unmapped_categories"] == ["category_a", "category_b"]

    payments = {row["payment_type"]: row for row in payload["payment_types"]}
    assert payments["credit_card"]["orders"] == 3
    assert payments["boleto"]["orders"] == 2
    assert payments["voucher"]["orders"] == 1

    assert payload["worst_late_states"]
    assert payload["worst_late_states"][0]["late_rate"] == 1.0
    assert payload["recommendations"]
    assert payload["source"]["files"][0]["sha256"] == "a" * 64

    # 必须能严格序列化，不能出现 NaN/Infinity。
    json.dumps(payload, ensure_ascii=False, allow_nan=False)


def test_stage_review_and_association_metrics_match_fixture(fixture_data):
    payload = metrics.compute_insights(fixture_data, _manifest())

    stages = {row["stage"]: row for row in payload["fulfillment_stages"]["stages"]}
    assert payload["fulfillment_stages"]["sample_orders"] == 5
    assert payload["fulfillment_stages"]["total_median_days"] == 5.0
    assert stages["approval"]["median"] == 1.0
    assert stages["handoff"]["median"] == 23.0
    assert stages["transit"]["median"] == 6.0
    assert stages["transit"]["late_median"] == 8.5
    assert stages["transit"]["ontime_median"] == 2.0
    assert stages["transit"]["late_vs_ontime"] == 4.25
    assert fixture_data.quality["negative_stage_durations"] == {
        "approval_hours": 0,
        "handoff_hours": 0,
        "transit_days": 1,
    }

    response = payload["review_response"]
    assert response["answered_orders"] == 4
    assert response["median_hours"] == 10.0
    assert response["within_24h_rate"] == 0.75
    assert response["within_48h_rate"] == 1.0
    by_score = {row["score"]: row["median_hours"] for row in response["by_score"]}
    assert by_score[1] == 34.0
    assert by_score[2] == 10.0
    assert response["low_vs_high"]["low_median_hours"] == 22.0
    assert response["low_vs_high"]["high_median_hours"] == 10.0
    assert response["low_vs_high"]["ratio"] == 2.2

    association = payload["association"]
    assert association["n"] == 4
    assert association["cells"] == {
        "late_low": 2,
        "late_other": 0,
        "ontime_low": 0,
        "ontime_other": 2,
    }
    assert association["chi2"] == 4.0
    assert association["cramers_v"] == 1.0
    assert association["p_value"] == pytest.approx(0.0455, abs=5e-4)
    assert association["odds_ratio"] is None
    assert association["significant"] is True


def test_association_with_known_2x2_table():
    frame = pd.DataFrame(
        {
            "order_status": ["delivered"] * 100,
            "order_delivered_customer_date": pd.Timestamp("2020-01-10"),
            "order_estimated_delivery_date": pd.Timestamp("2020-01-10"),
            "delay_days": [5] * 20 + [-1] * 80,
            "review_score": [1] * 10 + [5] * 10 + [1] * 5 + [5] * 75,
        }
    )
    association = metrics._association(frame)
    assert association["cells"] == {
        "late_low": 10,
        "late_other": 10,
        "ontime_low": 5,
        "ontime_other": 75,
    }
    assert association["chi2"] == pytest.approx(24.0196, abs=1e-4)
    assert association["cramers_v"] == pytest.approx(0.4901, abs=1e-3)
    assert association["odds_ratio"] == 15.0
    low, high = association["odds_ratio_ci95"]
    assert low < 15 < high
    assert association["significant"] is True


def test_report_writes_json_and_markdown(fixture_data, tmp_path: Path):
    payload = metrics.compute_insights(fixture_data, _manifest())
    report_dir = tmp_path / "report"
    outputs = report.write_outputs(payload, tmp_path, report_dir, figures=[])
    assert outputs["insights"].is_file()
    assert outputs["report"].is_file()
    text = outputs["report"].read_text(encoding="utf-8")
    assert "数据来源与真实性核验" in text
    assert "订单状态映射" in text
    assert "工单分类关联信号" in text
    assert "系统服务事件表" in text
    assert "售后类型" in text
    assert "品类映射覆盖" in text
    assert "系统商品分组优先级" in text
    assert "统计检验" in text
    assert "履约阶段耗时与瓶颈定位" in text
    assert "评价提交时延" in text
    assert "时间戳倒挂" in text
    assert "olist_orders_dataset.csv" in text
    assert "复现方式" in text
    saved = json.loads(outputs["insights"].read_text(encoding="utf-8"))
    assert saved["schema_version"] == 3
    assert saved["overview"]["orders"] == 6
    assert saved["fulfillment_stages"]["stages"]
    assert saved["association"]["n"] > 0
    assert saved["review_response"]["answered_orders"] > 0


def test_runtime_loader_handles_missing_valid_and_invalid(tmp_path: Path):
    runtime_insights.reset_cache()
    missing = runtime_insights.load(tmp_path / "missing.json")
    assert missing["available"] is False
    assert "尚未生成" in missing["reason"]

    valid_path = tmp_path / "insights.json"
    dataset.write_json_atomic(valid_path, {"schema_version": 3, "overview": {"orders": 1}})
    runtime_insights.reset_cache()
    valid = runtime_insights.load(valid_path)
    assert valid["available"] is True
    assert valid["overview"]["orders"] == 1

    stale_path = tmp_path / "stale.json"
    dataset.write_json_atomic(stale_path, {"schema_version": 2, "overview": {"orders": 1}})
    runtime_insights.reset_cache()
    stale = runtime_insights.load(stale_path)
    assert stale["available"] is False
    assert "版本不兼容" in stale["reason"]

    invalid_path = tmp_path / "invalid.json"
    invalid_path.write_text("{not-json", encoding="utf-8")
    runtime_insights.reset_cache()
    invalid = runtime_insights.load(invalid_path)
    assert invalid["available"] is False
    runtime_insights.reset_cache()


def test_market_api_requires_manager_and_returns_insights():
    client = TestClient(main.app)
    assert client.get("/api/insights/market").status_code == 401

    main.app.dependency_overrides[auth.require_manager] = lambda: "manager"
    try:
        response = client.get("/api/insights/market")
    finally:
        main.app.dependency_overrides.pop(auth.require_manager, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["available"] is True
    assert payload["overview"]["orders"] == 99441
    assert payload["source"]["files"]


def test_committed_data_artifacts_are_consistent():
    manifest = dataset.load_manifest()
    assert manifest is not None, "缺少 data/external/olist/manifest.json"
    assert manifest["schema_version"] == 1
    assert len(manifest["files"]) == 7
    for item in manifest["files"]:
        assert item["url"].startswith("https://")
        assert item["rows"] > 0
        assert item["bytes"] > 0
        assert len(item["sha256"]) == 64

    insights_path = ROOT / "data" / "external" / "olist" / "processed" / "insights.json"
    assert insights_path.is_file(), "缺少 processed/insights.json"
    payload = json.loads(insights_path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 3
    assert payload["source"]["files"], "insights.json 缺少来源文件"
    assert payload["source"]["totals"]["rows"] == manifest["totals"]["rows"]
    assert [item["name"] for item in payload["source"]["files"]] == [
        item["name"] for item in manifest["files"]
    ]
    service_events = payload["service_events"]
    assert [item["category"] for item in service_events["rows"]] == list(
        service_mapping.SYSTEM_TICKET_CATEGORIES
    )
    assert service_events["linked_events"] > service_events["unique_orders"] > 0
    assert all("status_counts_system" in item for item in service_events["rows"])
    assert all(len(item["samples"]) <= 3 for item in service_events["rows"])
    assert payload["category_groups"]
    assert payload["overview"]["status_counts_system"]["已完成"] > 0
    assert payload["system_alignment"]["raw_category_count"] >= 70
    assert payload["system_alignment"]["unmapped_categories"] == []
    stages = payload["fulfillment_stages"]["stages"]
    assert [row["stage"] for row in stages] == ["approval", "handoff", "transit"]
    assert stages[-1]["median_share"] > 0.5, "运输段应占中位总时长的一半以上"
    assert all(row["late_vs_ontime"] is not None for row in stages)
    association = payload["association"]
    assert association["significant"] is True
    assert association["odds_ratio"] > 1
    assert len(association["odds_ratio_ci95"]) == 2
    assert payload["review_response"]["median_hours"] > 0
    assert payload["quality"]["negative_stage_durations"]
    report_text = (ROOT / "reports" / "market-insights" / "report.md").read_text(encoding="utf-8")
    assert "履约阶段耗时与瓶颈定位" in report_text
    assert "评价提交时延" in report_text
    assert "时间戳倒挂" in report_text
    json.dumps(payload, ensure_ascii=False, allow_nan=False)
