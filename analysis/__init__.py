"""独立数据分析模块。

职责边界：
  - ``dataset``：真实公开数据的来源清单、下载和 SHA-256 完整性校验（仅标准库）。
  - ``etl``：把 Olist 原始 CSV 清洗、关联成可分析的数据集（pandas）。
  - ``metrics``：计算订单、交付、评价、品类和地区指标（pandas）。
  - ``service_mapping``：把外部订单状态、商品品类和订单事件映射到本系统口径。
  - ``events``：把订单事件展开成本系统的服务事件表（工单分类、售后类型、处理角色）。
  - ``charts``：生成报告图表（matplotlib）。
  - ``report``：输出 Markdown 报告和供 Web 读取的 insights.json。

Web 运行时只读取 ``data/external/olist/processed/insights.json``，不会在请求中
加载 pandas 或访问原始数据。
"""

__version__ = "1.2.0"
