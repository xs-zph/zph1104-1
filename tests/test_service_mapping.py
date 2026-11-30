"""业务口径映射的单元测试：分类一致性、状态映射和品类覆盖。"""
from __future__ import annotations

from app.categories import CATEGORIES

from analysis import service_mapping


def test_ticket_categories_match_web_system():
    assert list(service_mapping.SYSTEM_TICKET_CATEGORIES) == CATEGORIES


def test_every_service_intent_uses_a_system_category_and_unique_signal():
    rules = service_mapping.SERVICE_INTENT_RULES
    assert {rule["category"] for rule in rules} == set(CATEGORIES)
    signals = [rule["signal"] for rule in rules]
    assert len(signals) == len(set(signals))
    assert set(service_mapping.CATEGORY_OPERATIONS) == set(CATEGORIES)


def test_service_event_operations_use_system_after_sale_types():
    valid_types = {None, "cancel", "return", "refund", "repair"}
    for operations in service_mapping.CATEGORY_OPERATIONS.values():
        assert operations["after_sale_type"] in valid_types
        assert operations["handling_role"]
        assert isinstance(operations["requires_human"], bool)
        label = service_mapping.AFTER_SALE_LABELS.get(operations["after_sale_type"])
        assert operations["after_sale_type"] is None or label


def test_intent_priority_thresholds():
    assert service_mapping.intent_priority("发票问题", None) == "待补充"
    assert service_mapping.intent_priority("退款纠纷", 0.001) == "高"
    assert service_mapping.intent_priority("商品咨询", 0.12) == "高"
    assert service_mapping.intent_priority("商品咨询", 0.02) == "中"
    assert service_mapping.intent_priority("商品咨询", 0.001) == "低"


def test_order_status_mapping_stays_inside_system_statuses():
    system_statuses = set(service_mapping.SYSTEM_STATUS_ORDER)
    for target in service_mapping.OLIST_TO_SYSTEM_STATUS.values():
        assert target in system_statuses
        assert target != "其他"


def test_each_raw_category_belongs_to_exactly_one_group():
    seen: dict[str, str] = {}
    for group, categories in service_mapping.CATEGORY_GROUP_MEMBERS.items():
        assert group in service_mapping.CATEGORY_GROUP_ORDER
        for category in categories:
            assert category not in seen, f"{category} 同时出现在 {seen[category]} 和 {group}"
            seen[category] = group


def test_unknown_and_missing_categories_fall_back_to_other():
    assert service_mapping.category_group("brand_new_category") == "其他"
    assert service_mapping.category_group(None) == "其他"
    assert service_mapping.system_status("new_status") == "其他"
    assert service_mapping.system_status(None) == "其他"


def test_unmapped_categories_reports_only_unknown_values():
    categories = ["bed_bath_table", "brand_new_category", None, float("nan"), "unknown"]
    assert service_mapping.unmapped_categories(categories) == ["brand_new_category"]
