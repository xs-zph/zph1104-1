"""把外部公开数据映射到本系统业务口径。

本模块只放常量和不依赖 pandas 的纯函数，供 ``analysis.metrics`` 与测试共用：

- 订单状态：Olist 状态 → 本系统订单状态（待发货/运输中/已完成/已取消）。
- 商品品类：74 个原始英文品类 → 系统使用的 12 个商品分组（含“其他”）。
- 工单分类：本系统 7 类工单 → 可观测的订单事件关联信号。

映射只用于运营分析，不代表系统真实工单量；无法从数据源推导的字段
（例如发票问题）会明确标记为缺失，而不是用其他指标替代。
"""
from __future__ import annotations

from collections.abc import Iterable

# 与 app/categories.py 保持一致；analysis 不反向依赖 Web 代码。
SYSTEM_TICKET_CATEGORIES = (
    "物流查询",
    "退货申请",
    "商品咨询",
    "售后维修",
    "发票问题",
    "退款纠纷",
    "人工处理工单",
)

# Olist 订单状态 → 本系统订单状态。
OLIST_TO_SYSTEM_STATUS = {
    "delivered": "已完成",
    "shipped": "运输中",
    "canceled": "已取消",
    "unavailable": "已取消",
    "invoiced": "待发货",
    "processing": "待发货",
    "created": "待发货",
    "approved": "待发货",
}

SYSTEM_STATUS_ORDER = ("待发货", "运输中", "已完成", "已取消", "其他")

# 商品分组顺序即页面展示顺序；未命中的品类统一归入“其他”。
CATEGORY_GROUP_ORDER = (
    "数码电子",
    "家居生活",
    "美妆健康",
    "运动户外",
    "服饰配件",
    "母婴玩具",
    "食品饮料",
    "图书文娱",
    "汽车工业",
    "宠物用品",
    "文具办公",
    "其他",
)

CATEGORY_GROUP_MEMBERS = {
    "数码电子": {
        "computers_accessories",
        "telephony",
        "electronics",
        "audio",
        "tablets_printing_image",
        "telephony_fixed",
        "fixed_telephony",
        "computers",
        "pc_gamer",
        "consoles_games",
        "cine_photo",
    },
    "家居生活": {
        "bed_bath_table",
        "furniture_decor",
        "housewares",
        "garden_tools",
        "home_construction",
        "construction_tools_construction",
        "construction_tools_safety",
        "construction_tools_lights",
        "costruction_tools_garden",
        "costruction_tools_tools",
        "furniture_living_room",
        "kitchen_dining_laundry_garden_furniture",
        "home_confort",
        "home_comfort_2",
        "furniture_bedroom",
        "furniture_mattress_and_upholstery",
        "furniture_office",
        "office_furniture",
        "la_cuisine",
        "home_appliances",
        "home_appliances_2",
        "small_appliances",
        "small_appliances_home_oven_and_coffee",
        "air_conditioning",
        "signaling_and_security",
        "security_and_services",
        "christmas_supplies",
        "flowers",
        "party_supplies",
        "portateis_cozinha_e_preparadores_de_alimentos",
    },
    "美妆健康": {"health_beauty", "perfumery"},
    "运动户外": {"sports_leisure", "fashion_sport"},
    "服饰配件": {
        "watches_gifts",
        "fashion_bags_accessories",
        "luggage_accessories",
        "fashion_shoes",
        "fashion_male_clothing",
        "fashion_female_clothing",
        "male_clothing",
        "female_clothing",
        "fashion_underwear_beach",
        "fashio_female_clothing",
    },
    "母婴玩具": {"baby", "toys", "diapers_and_hygiene", "fashion_childrens_clothes"},
    "食品饮料": {"drinks", "food", "food_drink"},
    "图书文娱": {
        "books_general_interest",
        "books_technical",
        "books_imported",
        "cds_dvds_musicals",
        "dvds_blu_ray",
        "music",
        "art",
        "arts_and_craftmanship",
        "cool_stuff",
        "musical_instruments",
    },
    "汽车工业": {"auto", "agro_industry_and_commerce", "industry_commerce_and_business"},
    "宠物用品": {"pet_shop"},
    "文具办公": {"stationery"},
    "其他": {"unknown", "market_place"},
}

_CATEGORY_TO_GROUP = {
    category: group
    for group, categories in CATEGORY_GROUP_MEMBERS.items()
    for category in categories
}

# 工单分类 → 订单事件关联信号。signal 由 metrics 计算：
#   late / return_proxy / low_score / durable_low / dispute / manual / invoice_missing
# 7 类工单落到本系统售后流程时使用的字段。
# after_sale_type 与 app/after_sale.py 的申请类型一致：cancel / return / refund / repair；
# None 表示该类工单不生成售后申请，只走咨询或人工处理。
CATEGORY_OPERATIONS = {
    "物流查询": {"after_sale_type": None, "handling_role": "客服坐席", "requires_human": False},
    "退货申请": {"after_sale_type": "return", "handling_role": "售后专员", "requires_human": False},
    "商品咨询": {"after_sale_type": None, "handling_role": "客服坐席", "requires_human": False},
    "售后维修": {"after_sale_type": "repair", "handling_role": "售后专员", "requires_human": False},
    "发票问题": {"after_sale_type": None, "handling_role": "财务专员", "requires_human": False},
    "退款纠纷": {"after_sale_type": "refund", "handling_role": "人工坐席", "requires_human": True},
    "人工处理工单": {"after_sale_type": None, "handling_role": "人工坐席", "requires_human": True},
}

AFTER_SALE_LABELS = {
    "cancel": "取消订单",
    "return": "退货申请",
    "refund": "退款申请",
    "repair": "售后维修",
}

HIGH_PRIORITY_CATEGORIES = frozenset({"物流查询", "退款纠纷", "人工处理工单"})

SERVICE_INTENT_RULES = (
    {
        "category": "物流查询",
        "category_en": "Logistics inquiry",
        "signal": "late",
        "signal_label": "延迟签收订单",
        "basis": "已签收且晚于预计送达日期的订单",
        "action": "预计送达前 1-2 天主动推送物流进度；延迟 ≥ 8 天自动升级人工",
    },
    {
        "category": "退货申请",
        "category_en": "Return request",
        "signal": "return_proxy",
        "signal_label": "取消/无法履约订单",
        "basis": "取消或无法履约订单；数据源没有退货字段，以此作为退货类诉求的近似",
        "action": "在订单详情页提供退货/取消自助入口，并校验售后状态避免重复提交",
    },
    {
        "category": "商品咨询",
        "category_en": "Product inquiry",
        "signal": "low_score",
        "signal_label": "差评订单",
        "basis": "评分 ≤ 2 的订单；用于定位商品描述、质量和适配咨询的高发商品分组",
        "action": "按热点商品分组补充尺寸、材质、适配型号 FAQ；低分订单进入回访队列",
    },
    {
        "category": "售后维修",
        "category_en": "After-sales repair",
        "signal": "durable_low",
        "signal_label": "耐用品差评订单",
        "basis": "数码电子/家居生活分组的差评订单，维修与换货诉求相对集中",
        "action": "耐用品差评订单进入维修/换货回访队列，优先核对保修条件",
    },
    {
        "category": "发票问题",
        "category_en": "Invoice",
        "signal": "invoice_missing",
        "signal_label": "数据源不含发票字段",
        "basis": "Olist 数据没有发票字段，无法从公开数据推导发票诉求量",
        "action": "沿用现有发票 FAQ 和人工流程，不引用外部估算",
    },
    {
        "category": "退款纠纷",
        "category_en": "Refund dispute",
        "signal": "dispute",
        "signal_label": "取消且差评订单",
        "basis": "取消/无法履约且评分 ≤ 2 的订单，退款纠纷风险最高",
        "action": "已取消且差评订单强制转人工，核对退款状态与到账时限",
    },
    {
        "category": "人工处理工单",
        "category_en": "Manual handling",
        "signal": "manual",
        "signal_label": "严重延迟且差评订单",
        "basis": "延迟 ≥ 8 天且评分 ≤ 2 的订单，需要人工安抚和跨部门处理",
        "action": "严重延迟且差评订单优先人工，先安抚再处理物流或退款",
    },
)


def category_group(category: str | None) -> str:
    """返回品类所属的系统商品分组；未知品类归入“其他”。"""
    return _CATEGORY_TO_GROUP.get(str(category), "其他")


def system_status(status: str | None) -> str:
    """返回订单状态对应的系统状态；未映射状态归入“其他”。"""
    return OLIST_TO_SYSTEM_STATUS.get(str(status), "其他")


def intent_priority(category: str, share: float | None) -> str:
    """按工单分类和关联订单占比给出运营优先级。"""
    if share is None:
        return "待补充"
    if category in HIGH_PRIORITY_CATEGORIES or share >= 0.10:
        return "高"
    if share >= 0.01:
        return "中"
    return "低"


def unmapped_categories(categories: Iterable[object]) -> list[str]:
    """返回没有登记到系统商品分组的原始品类。

    用于数据质量检查：上游新增或拼写变化的品类不会被静默吞掉，而是通过
    ``insights.json`` 的 ``system_alignment.unmapped_categories`` 暴露出来。
    """
    unknown: set[str] = set()
    for value in categories:
        if value is None:
            continue
        if isinstance(value, float) and value != value:  # NaN
            continue
        name = str(value)
        if name not in _CATEGORY_TO_GROUP:
            unknown.add(name)
    return sorted(unknown)
