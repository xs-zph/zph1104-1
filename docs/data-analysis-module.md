# 数据分析模块设计说明

> 模块位置：`analysis/`（离线分析） + `app/insights.py`（运行时只读）  
> 数据源：Olist 公开巴西电商数据集（真实公开数据，非模拟）  
> 首次核验：2026-11-23；最近更新：2026-11-30  
> 对应产物：`data/external/olist/processed/insights.json`、`reports/market-insights/report.md`

## 1. 为什么需要这个模块

课程/项目要求包含一个专门的数据分析模块，并明确要求：

1. 软件开发按软件工程模块拆分，不能只做纯软件；
2. 主体可以是网站或 AI Agent 检索系统；
3. 数据分析模块的数据来源必须真实，可从网络下载、数据年刊等公开渠道获取，并能证明不是虚构数据。

现有系统已经能处理工单分类、RAG、人工升级和售后闭环，但原 `app/metrics.py` 只统计系统内部
（且部分是演示/模拟）的工单。它无法回答“真实电商场景下，哪些因素驱动客服需求”这类问题。

本模块用真实的公开订单与评价数据，分析交付延迟、差评、品类热点和旺季，再把结论回流到
AI 客服的路由、知识库和坐席配置中。它与 Web 系统是两个独立模块，通过预计算 JSON 解耦。

## 2. 模块边界

```
analysis/                    离线数据分析模块（pandas / matplotlib）
├── dataset.py               数据源清单、下载 URL、字节数、行数、SHA-256 校验
├── etl.py                   清洗、评价去重、主品类、延迟字段、订单宽表
├── service_mapping.py       外部状态/品类/订单事件 → 本系统业务口径
├── events.py                订单事件 → 系统服务事件表（工单/售后/角色/转人工）
├── metrics.py               总览、延迟影响、履约阶段、统计检验、评价时延、月度、品类、支付、地区、建议
├── charts.py                matplotlib 图表（英文标签，避免服务器缺中文字体）
└── report.py                Markdown 报告 + insights.json 输出

scripts/
├── fetch_market_data.py     下载并校验原始 CSV，写入 manifest.json
└── build_market_insights.py 运行 ETL + 指标 + 图表 + 报告

app/insights.py              Web 运行时：只读 insights.json，带 mtime 缓存和降级
app/main.py                  GET /api/insights/market（仅经理）
templates/manager.html       经理仪表盘“08 / SERVICE ANALYTICS”
static/manager.js            原生 SVG/CSS 渲染，不引入前端图表库
```

**依赖隔离**：pandas、numpy、matplotlib 只放在 `requirements-analysis.txt`，不进入
`requirements.txt`。Vercel/Serverless 运行时仍然只加载基础依赖，`app/insights.py` 只用标准库
`json` 读取一个小文件。

## 3. 数据来源与真实性证据

| 证据 | 位置 |
| --- | --- |
| 公开仓库地址 | https://github.com/olist/work-at-olist-data |
| 原始发布页 | https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce |
| 许可证 | 镜像 MIT；Kaggle 数据页 CC BY-NC-SA 4.0 |
| 文件名、行数、字节数 | `data/external/olist/manifest.json` |
| 每个文件完整 SHA-256 | `manifest.json` 的 `files[].sha256` |
| 报告中的哈希前缀 | `reports/market-insights/report.md` 第 1 节 |
| 复核命令 | `python scripts/fetch_market_data.py --verify-only` |

首次下载核验结果：7 个文件、547,664 行、63,706,319 字节。脚本把预期字节数、行数和 SHA-256
写死在 `analysis/dataset.py`，上游数据一旦变化会明确报错，而不是静默生成另一份报告。

## 4. 数据流

```
公开 CSV ──fetch_market_data.py──▶ raw/*.csv + manifest.json
                                        │
                                        ▼
                              etl.load_and_prepare()
                          （清洗 / 去重 / 关联 / 派生字段）
                                        │
                                        ▼
                              metrics.compute_insights()
                    （总览 / 延迟 / 履约阶段 / 统计检验 / 月度 / 品类 / 地区）
                              │                    │
                              ▼                    ▼
                    charts.generate_charts()   report.write_outputs()
                              │                    │
                              ▼                    ▼
                    figures/*.png          report.md + insights.json
                                                    │
                                                    ▼
                                        app/insights.py（只读 JSON）
                                                    │
                                                    ▼
                                        GET /api/insights/market
                                                    │
                                                    ▼
                                          经理仪表盘 08 区块
```

## 5. 数据字典（使用到的核心字段）

| 表 | 字段 | 用途 |
| --- | --- | --- |
| orders | `order_id`、`order_status` | 订单主键、签收/取消状态 |
| orders | `order_purchase_timestamp` | 月度趋势、旺季判断 |
| orders | `order_approved_at` | 付款审批时间，履约阶段起点 |
| orders | `order_delivered_carrier_date` | 卖家交运时间，拆分交接与运输阶段 |
| orders | `order_delivered_customer_date` | 实际签收时间 |
| orders | `order_estimated_delivery_date` | 预计送达时间，计算延迟 |
| order_reviews | `review_score` | 1–5 分，差评和满意度 |
| order_reviews | `review_creation_date`、`review_answer_timestamp` | 评价创建与提交时间，计算提交时延 |
| order_items | `product_id`、`price`、`freight_value` | 主品类、GMV、客单价 |
| products | `product_category_name` | 品类 |
| category_translation | `product_category_name_english` | 品类英文名 |
| customers | `customer_state` | 地区延迟差异 |
| order_payments | `payment_type`、`payment_installments` | 支付方式和分期 |

## 6. 指标定义

| 指标 | 计算方式 |
| --- | --- |
| 差评率 | 评分 ≤ 2 的订单数 / 有评价订单数 |
| 延迟交付率 | 签收日期 > 预计送达日期的订单数 / 已签收且有送达时间的订单数 |
| 严重延迟率 | 延迟 ≥ 8 天的订单数 / 同上 |
| 平均延迟天数 | 签收日期 − 预计送达日期，负数表示提前 |
| 履约阶段耗时 | 审批（下单→审批）、交接（审批→交运）、运输（交运→签收）；负值按缺失处理 |
| 阶段占比 | 各阶段耗时 ÷ 下单到签收总时长，取中位数 |
| 延迟放大倍数 | 延迟订单阶段中位耗时 ÷ 准时订单阶段中位耗时 |
| 卡方检验 | 2×2 “是否延迟 × 是否差评”检验，自由度 1；p 值由卡方生存函数计算 |
| Cramér's V | √(χ²/n)，衡量关联强度，0–1 |
| 优势比（OR） | (延迟且差评 × 准时且不差评) / (延迟且不差评 × 准时且差评)，附 95% CI |
| 评价提交时延 | `review_answer_timestamp` − `review_creation_date`，单位小时 |
| 主品类 | 订单内 `price + freight_value` 最高的品类 |
| 低分订单估算 | 品类订单数 × 品类差评率，用于排序客服优先级 |
| 月度旺季倍数 | 峰值月订单量 / 完整月份平均订单量 |
| GMV | 全部订单商品 `price + freight_value` 合计 |
| 客单价 | GMV / 有商品明细的订单数 |

评价去重规则：同一订单多条评价时保留 `review_creation_date` /
`review_answer_timestamp` 最新的一条。原始 99,224 条评价去重后为 98,673 条，删除 551 条重复。

## 7. 与系统业务口径的对齐

外部数据不直接以巴西市场原貌展示。`analysis/service_mapping.py` 把订单状态、商品品类和
订单事件映射到本系统的业务口径，避免仪表盘出现与系统无关的地名和字段。

### 7.1 订单状态映射

| 外部订单状态 | 本系统订单状态 | 订单数 |
| --- | --- | ---: |
| delivered | 已完成 | 96,478 |
| shipped | 运输中 | 1,107 |
| canceled / unavailable | 已取消 | 1,234 |
| invoiced / processing / created / approved | 待发货 | 622 |
| 其他 | 其他 | 0 |

### 7.2 7 类工单关联信号

下表不是“系统实际工单量”，而是从外部订单中可观测到的关联信号量。同一订单可能同时计入
多个分类，因此不能相加。

| 本系统工单分类 | 关联信号 | 关联订单 | 优先级 | 依据 |
| --- | --- | ---: | --- | --- |
| 物流查询 | 延迟签收订单 | 6,534 | 高 | 晚于预计送达日期 |
| 退货申请 | 取消/无法履约订单 | 1,234 | 中 | 数据源无退货字段，用取消单近似 |
| 商品咨询 | 差评订单 | 14,495 | 高 | 评分 ≤ 2，质量/描述咨询高发 |
| 售后维修 | 耐用品差评订单 | 7,148 | 中 | 数码电子/家居生活分组差评 |
| 发票问题 | 数据源不含发票字段 | — | 待补充 | 不虚构、不用其他指标替代 |
| 退款纠纷 | 取消且差评订单 | 970 | 高 | 退款争议风险最高 |
| 人工处理工单 | 严重延迟且差评订单 | 2,205 | 高 | 延迟 ≥ 8 天且评分 ≤ 2 |

### 7.3 商品分组

74 个原始英文品类聚合为 12 个系统商品分组：数码电子、家居生活、美妆健康、运动户外、
服饰配件、母婴玩具、食品饮料、图书文娱、汽车工业、宠物用品、文具办公、其他。
差评订单最集中的分组是家居生活（约 4,467 单）和数码电子（约 2,147 单）。

流水线会统计 `system_alignment.unmapped_categories`：上游新增或拼写变化的品类不会被静默
归入“其他”，而是在报告和 JSON 中列出来，提醒补充映射。当前 74 个品类全部命中，未映射为 0。

### 7.4 系统服务事件表

`analysis/events.py` 把订单事件进一步展开成系统字段，而不是只给一个分类计数：

| 字段 | 来源 |
| --- | --- |
| `category` | 本系统 7 类工单 |
| `system_status` | 订单状态映射后的待发货/运输中/已完成/已取消 |
| `after_sale_type` | 本系统售后申请类型 `cancel / return / refund / repair`，不适用时为空 |
| `handling_role` | 建议处理角色（客服坐席/售后专员/财务专员/人工坐席） |
| `requires_human` | 是否必须转人工（退款纠纷、人工处理工单） |
| `status_counts_system` | 该分类下关联订单的系统状态分布 |
| `top_product_groups` | 关联订单最集中的 3 个系统商品分组 |
| `samples` | 每类最多 3 条真实公开订单样例 |

当前生成结果：32,586 条关联事件，去重后 17,311 个订单。事件会重叠，`linked_events`
不能当作系统实际工单量；明细只保留样例，聚合结果写入 `insights.json`。

### 7.5 页面展示

经理仪表盘“08 / SERVICE ANALYTICS”展示 KPI、系统订单状态分布、延迟影响表（含卡方检验）、
售后热点商品分组、履约阶段耗时、评价提交时延、系统服务事件表、月度趋势、落地建议和
数据来源。事件表直接展示每类工单的售后类型、建议角色、是否转人工、系统状态分布和 Top
商品分组。巴西州名只保留在报告附录，不进入客服运营口径。

## 8. 履约阶段与统计检验（2026-11-30）

### 8.1 方法

- **阶段拆解**：对已签收订单计算三段耗时——审批（`order_approved_at` −
  `order_purchase_timestamp`）、卖家交接（`order_delivered_carrier_date` −
  `order_approved_at`）、运输（`order_delivered_customer_date` −
  `order_delivered_carrier_date`）。负数表示时间戳倒挂，按缺失处理并计入质量报告；
  中位数和 P90 对长尾更稳健。
- **卡方检验**：把订单分成“延迟 / 准时”和“差评 / 非差评”的 2×2 列联表，
  计算 χ² = n(ad−bc)² / ((a+b)(c+d)(a+c)(b+d))；自由度为 1，p 值用卡方生存函数
  `erfc(√(χ²/2))` 计算，不引入 scipy。
- **效应量**：Cramér's V = √(χ²/n)；优势比 OR = ad/(bc)，并用 log OR 的标准误
  √(1/a+1/b+1/c+1/d) 计算 95% 置信区间。
- **评价提交时延**：`review_answer_timestamp` − `review_creation_date`，用于描述客户
  提交评价的快慢，不等同于客服人工响应时长。

### 8.2 结果

| 履约阶段 | 中位耗时 | 占总时长 | 延迟订单中位 | 准时订单中位 | 延迟/准时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 下单到付款审批 | 0.34 小时 | 0.2% | 0.40 小时 | 0.34 小时 | 1.19× |
| 审批到交运 | 44.38 小时 | 19.6% | 73.60 小时 | 43.02 小时 | 1.71× |
| 交运到客户签收 | 7.10 天 | 75.9% | 26.20 天 | 6.95 天 | 3.77× |

整单中位时长为 10.22 天，P90 为 23.10 天。延迟主要拉长在运输段，而不是付款审批，
说明客服侧只催订单状态作用有限，需要接入承运交接和运输节点数据。

延迟 × 差评的 2×2 卡方检验（n = 95,824）结果为 χ² = 15,059.39，p < 0.001，
Cramér's V = 0.396，OR = 16.25（95% CI 15.37–17.18）。延迟订单的差评风险显著更高，
但这是关联而非因果，仍需控制品类、卖家、地区等混杂因素。

评价提交时延中位 40.21 小时，P90 116.50 小时，24 小时内提交占 24.6%，48 小时内占
55.8%。差评与好评的中位提交时延分别为 37.98 和 40.42 小时（比值 0.94），差异很小，
说明该指标主要反映评价系统节奏，报告中保留它用于说明边界而不是制造结论。

### 8.3 页面展示

经理仪表盘新增“履约阶段耗时”和“评价提交时延”两个面板；延迟影响表下方展示卡方检验的
n、χ²、p 值、Cramér's V 和优势比，避免只给相关比例而不给统计依据。

## 9. 真实数据发现（2026-11-30 运行）

| 指标 | 结果 |
| --- | ---: |
| 订单数 | 99,441 |
| 已签收率 | 97.02% |
| 有评价订单 | 98,673（覆盖率 99.23%） |
| 平均评分 | 4.086 / 5 |
| 差评率 | 14.69% |
| 延迟交付率 | 6.77%（6,534 单） |
| 严重延迟率 | 2.97%（2,862 单） |
| 延迟 ≥ 15 天订单差评率 | 78.35% |
| 准时/提前订单差评率 | 9.27% |
| 延迟 × 差评卡方检验 | χ²=15,059.39，p<0.001，Cramér's V=0.396，OR=16.25（95% CI 15.37–17.18） |
| 履约阶段占比 | 运输 75.9%，卖家交接 19.6%，付款审批 0.2% |
| 延迟订单运输耗时 | 中位 26.20 天，准时订单 6.95 天（3.77 倍） |
| 评价提交时延 | 中位 40.21 小时，24 小时内 24.6% |
| 旺季 | 2017-11（7,544 单，为完整月份均值的 1.52 倍） |

完整数字、图表和品类榜单见 [`reports/market-insights/report.md`](../reports/market-insights/report.md)。

## 10. 与 AI 客服系统的结合

1. **路由**：延迟 ≥ 8 天的订单在真实数据中差评率显著升高，可作为“物流异常 → 优先人工/主动关怀”的规则依据。
2. **知识库**：商品分组差评榜直接给出 FAQ 补充优先级（家居生活、数码电子）。
3. **坐席配置**：2017-11 旺季订单量为均值 1.52 倍，可作为扩容与排班的量化依据。
4. **话术分层**：高延迟区域的延迟率高于整体，可按区域配置预计送达说明，但不把巴西州名当作系统业务区域。
5. **反馈闭环**：把“评分 ≤ 2”作为差评自动打标条件，接入现有反馈标签和人工回访队列。
6. **工单映射**：物流查询、退款纠纷和人工处理工单按信号量配置路由阈值；发票问题因数据源缺失保持现有流程。

这些是分析结论，不是自动决策；生产使用前应在真实业务数据上重新验证。

## 11. 工程保障

- **可复现**：固定下载 URL、行数、字节数、SHA-256；脚本无随机性。
- **可观测**：报告保存数据期间、下载时间、处理脚本、模块版本和 Git commit。
- **可降级**：`app/insights.py` 在文件缺失、JSON 损坏或版本不兼容时返回 `available=false`，
  经理页面显示“数据未生成”，不影响其他仪表盘功能。
- **依赖隔离**：分析依赖只在 `requirements-analysis.txt`；Web 基础包不增加 pandas/matplotlib。
- **测试**：`tests/test_market_insights.py` 覆盖评价去重、延迟分桶、主品类、指标口径、
  履约阶段耗时与负值过滤、评价提交时延、已知 2×2 表的卡方/Cramér's V/优势比、
  JSON 严格序列化、报告输出、运行时读取、经理权限接口和提交产物一致性；
  `tests/test_service_mapping.py` 校验 7 类工单与 Web 系统一致、每个原始品类只属于一个
  分组、未知状态/品类回退“其他”，以及未映射品类诊断。
- **CI**：GitHub Actions 安装 `requirements-dev.txt`，编译 `app analysis scripts tests` 并运行全量测试。

## 12. 验收方式

```bash
pip install -r requirements-analysis.txt
python scripts/fetch_market_data.py --verify-only
python -m pytest -q tests/test_market_insights.py
python scripts/build_market_insights.py
python -m pytest -q
```

验收标准：

- `--verify-only` 校验 7 个文件全部通过；
- 分析测试全部通过；
- `insights.json` 无 NaN/Infinity，`overview.orders` 与原 CSV 行数一致；
- 经理登录后能在仪表盘看到真实数据 KPI、系统订单状态分布、延迟表与卡方检验、商品分组优先级、
  履约阶段耗时、评价提交时延、7 类工单关联信号、月度趋势和来源信息；
- 页面不出现巴西州名、原始英文品类等与系统无关的业务口径；
- 未登录或非经理访问 `/api/insights/market` 返回 401/403。

## 13. 局限

- 数据为 2016–2018 年巴西市场，不能直接代表中国或当前市场。
- 延迟与差评是相关关系，不是因果；存在品类、地区、卖家等混杂因素，卡方检验也不控制混杂。
- 履约阶段依赖源数据时间戳；交接段有 1,359 单、运输段有 23 单出现时间倒挂，已按缺失处理，
  可能低估部分订单的实际阶段耗时。
- 评价提交时延反映评价系统节奏，不等同于人工客服响应时长；差评与好评的时延差异很小，
  不能据此推断服务质量。
- 评价只覆盖有评价的订单，未评价订单的满意度未知。
- 主品类规则会忽略一单多品类中的次要品类。
- 原始数据许可证为 CC BY-NC-SA 4.0，本项目仅用于学习、课程演示和非商业用途。
