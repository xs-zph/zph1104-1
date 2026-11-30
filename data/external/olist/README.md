# Olist 公开电商数据（数据分析模块数据源）

本目录保存数据分析模块使用的真实公开数据。原始 CSV **不提交到 Git**（约 64 MB），
但来源清单、行数、字节数和 SHA-256 会提交，报告可由任何人在联网环境下载后复核。

## 1. 数据来源

| 项目 | 内容 |
| --- | --- |
| 数据集 | Brazilian E-Commerce Public Dataset by Olist |
| 发布方 | Olist |
| 镜像仓库 | https://github.com/olist/work-at-olist-data |
| 原始发布页 | https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce |
| 数据期间 | 2016-09 至 2018-10 |
| 许可证 | 镜像仓库 MIT License；Kaggle 数据页 **CC BY-NC-SA 4.0**（非商业使用） |
| 首次下载 | 2026-11-23 |

数据为 Olist 公开发布的脱敏巴西电商订单，包含订单状态、购买/签收/预计送达时间、
商品品类、支付方式、客户所在州和 1–5 分评价。项目只把数据用于学习、课程演示和非商业分析。

## 2. 文件与完整性

| 文件 | 数据表 | 行数 | 字节数 | SHA-256（前 16 位） |
| --- | --- | ---: | ---: | --- |
| `olist_orders_dataset.csv` | orders | 99,441 | 17,654,914 | `8df58ef3d2d7e994` |
| `olist_order_reviews_dataset.csv` | order_reviews | 99,224 | 14,451,670 | `012b61c7593e34f5` |
| `olist_order_items_dataset.csv` | order_items | 112,650 | 15,007,623 | `4f6abdbbc94036d0` |
| `olist_products_dataset.csv` | products | 32,951 | 2,379,446 | `3e6569628a17fbc7` |
| `product_category_name_translation.csv` | category_translation | 71 | 2,613 | `a81f0d1f27b27e72` |
| `olist_customers_dataset.csv` | customers | 99,441 | 8,562,270 | `c26c17f59f3027a6` |
| `olist_order_payments_dataset.csv` | order_payments | 103,886 | 5,647,783 | `61674868ed7b872a` |

合计 **7 个文件、547,664 行、63,706,319 字节**。完整哈希、下载 URL 和镜像地址见
[`manifest.json`](manifest.json)。

## 3. 下载与复核

```bash
# 安装分析依赖（不影响 Web 运行时依赖）
pip install -r requirements-analysis.txt

# 下载 7 个 CSV；已有文件会先校验再跳过
python scripts/fetch_market_data.py

# 只校验，不下载
python scripts/fetch_market_data.py --verify-only
```

`--verify-only` 会逐文件核对字节数、CSV 记录数和 SHA-256。任一项不一致都会返回非 0，
避免把被篡改或未下载完整的数据用于报告。

## 4. 生成分析产物

```bash
python scripts/build_market_insights.py
```

输出：

- `data/external/olist/processed/insights.json`：经理仪表盘读取的聚合指标。
- `reports/market-insights/report.md`：完整中文分析报告。
- `reports/market-insights/figures/*.png`：延迟、品类、月度趋势等图表。

## 5. 分析口径

| 口径 | 定义 |
| --- | --- |
| 差评 | 评价分 ≤ 2 |
| 延迟交付 | 签收日期晚于预计送达日期 |
| 严重延迟 | 延迟 ≥ 8 天 |
| 主品类 | 订单内商品总价（价格 + 运费）最高的品类 |
| 评价去重 | 同一订单多条评价保留评价时间最新的一条 |
| 完整月份 | 2017-01 至 2018-08；2016 年和 2018-09/10 为边界数据 |
| GMV | 全部订单的商品价格 + 运费合计，包含取消订单 |

## 6. 与本系统业务口径的映射

仪表盘和报告不直接把巴西市场原貌当作系统业务口径。`analysis/service_mapping.py` 负责：

| 外部字段/事件 | 映射到本系统 |
| --- | --- |
| `order_status` | 已完成 / 运输中 / 已取消 / 待发货 |
| 74 个英文品类 | 12 个系统商品分组（数码电子、家居生活等） |
| 延迟签收订单 | 物流查询关联信号 |
| 取消/无法履约订单 | 退货申请关联信号（无退货字段，用取消近似） |
| 差评订单 | 商品咨询关联信号 |
| 耐用品差评订单 | 售后维修关联信号 |
| 取消且差评订单 | 退款纠纷关联信号 |
| 严重延迟且差评订单 | 人工处理工单关联信号 |
| 发票字段 | 数据源缺失，标记“待补充”，不虚构 |

进一步地，`analysis/events.py` 把事件展开为系统字段：工单分类、系统订单状态、售后类型
（cancel / return / refund / repair）、建议处理角色、是否转人工、状态分布和 Top 商品分组。
当前得到 32,586 条关联事件、去重后 17,311 个订单，每个分类保留最多 3 条真实订单样例。

在订单宽表上还做了三项深化分析：

- **履约阶段拆解**：下单→审批、审批→交运、交运→签收三段耗时。运输段占中位总时长 75.9%，
  延迟订单运输中位 26.20 天，准时订单 6.95 天（3.77 倍）；时间戳倒挂的订单按缺失处理。
- **统计检验**：延迟 × 差评的 2×2 卡方检验，χ²=15,059.39，p<0.001，Cramér's V=0.396，
  优势比 16.25（95% CI 15.37–17.18）。只说明关联显著，不证明因果。
- **评价提交时延**：评价创建到提交的中位时延 40.21 小时，24 小时内占 24.6%；
  差评与好评差异很小，不能当作客服人工响应速度。

这些是**关联事件**，不是系统实际工单量；同一订单可能计入多个分类，不能相加。巴西州名只保留在
报告附录，不进入客服运营页面。

## 7. 使用边界

- 数据来自巴西市场，绝对值不能直接外推到中国；适合验证分析方法和客服运营假设。
- 延迟与差评是相关关系，不是因果；可能同时受品类、地区、卖家等因素影响。
- 原始数据许可证为 CC BY-NC-SA 4.0，不得用于商业用途。
