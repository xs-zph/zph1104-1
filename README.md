# AI 客服工单自动化系统

一个基于大模型的电商客服工单自动化系统，以**聊天式 AI 客服**的形式处理客户问题：**登录 → 对话 → 工单自动分类 → 条件路由 → Agent 工具回复 / RAG 知识库回复 / 人工升级**。

系统能把重复性咨询交给 AI 自动处理，把退款纠纷、复杂投诉等需要人工介入的问题自动升级给客服工作台跟进，从而提升客服效率。

> 技术栈：Python + FastAPI + DeepSeek API + MySQL + Qdrant（Chroma 降级）+ CrossEncoder Reranker + 本地 OCR + MCP

## 页面预览

| 登录入口 | 客户咨询 |
| --- | --- |
| ![小鹏登录页](images/01-login.png) | ![客户聊天页](images/02-customer.png) |

| 管理员账号管理 | 客服人工工作台 | 经理运营仪表盘 |
| --- | --- | --- |
| ![管理员后台](images/03-admin.png) | ![客服工作台](images/04-staff.png) | ![经理仪表盘](images/05-manager.png) |

## ✨ 功能特性

- **登录鉴权**：账号密码登录 + 后端 HttpOnly Cookie 会话，区分「系统管理员」「经理」「客服」「客户」四种角色
- **聊天式 AI 客服**：客户在聊天界面提问，AI 像真人客服一样自动回复
- **7 类工单自动分类**：物流查询、退货申请、商品咨询、售后维修、发票问题、退款纠纷、人工处理工单
  - 采用 **Few-shot + 类别边界对照** 提示词，同一次调用输出「分类 + 情绪 + 多诉求」
- **情绪识别与安抚**：识别负面/中性/正面情绪，极端负面（辱骂/强烈愤怒/持续讽刺/扬言投诉）强制转人工先安抚
- **条件路由（核心）**：根据「分类 + 置信度 + 情绪 + 多诉求」决定自动处理还是转人工
  - 投诉/纠纷意图、极端负面情绪、多诉求混杂 → 转人工
  - 置信度 < 0.85 → 转人工
  - 退款纠纷 / 人工处理工单 → 转人工
  - 其余可自动类别（物流/商品/发票/退货/售后）→ **场景化 Skill 召回后，Agent 调工具 + RAG 知识库**回复
- **RAG 防幻觉**：知识库检索 + 大模型生成，提示词强制「只依据知识库回答，不编造」
- **人工升级**：转人工的工单进入客服工作台，客服可接单、回复、等待客户、转派和结束，形成闭环
- **分权后台**：系统管理员只维护账号、密码、角色、启停用状态和客服操作权限；经理独立查看人工服务效果仪表盘
- **坐席协作**：人工工单支持原子接单、处理中 / 等待客户 / 已解决 / 已关闭状态和 SLA 到期提示
- **效果可量化**：自动处理率、分类准确率、平均耗时、情绪分布、满意度一目了然
- **工作台界面**：登录页 + 客户聊天页 + 客服工作台 + 管理员后台 + 经理仪表盘五套独立页面
- **日志系统**：运行日志写入 `logs/` 文件夹（不记录用户隐私信息）
- **场景化 Skills**：按场景、触发词和风险先召回 Top 3 工具，再交给 Transformer Agent 理解和决策，避免工具增加后全量暴露造成误召回
- **MCP 业务工具**：订单、物流、退款查询通过本地 stdio MCP Server 动态发现和调用；MCP 不可用时自动回退到内置工具
- **中心式多 Agent**：`main_agent` 统一调度、监管和裁决专业子 Agent；子 Agent 不能互相通信，只能通过结构化 JSON 向主 Agent 汇报
- **共享黑板**：主 Agent 写入工单级审计黑板，所有子 Agent 按任务读取，支持协作上下文留痕和结果重放
- **多 Agent 运行审计**：系统管理员可在后台查看脱敏后的任务摘要、子 Agent、状态和 JSON 事件轨迹
- **知识库文档导入**：管理员可上传 PDF、DOCX、Markdown 和 TXT，服务端在内存中提取文本、切块并索引，原文件不落盘
- **大模型并发治理**：统一使用有界任务队列和固定 worker，支持请求超时、瞬时错误重试、熔断保护；队列过载或上游不可用时自动转人工
- **真实数据分析模块**：独立的 `analysis/` 包处理 99,441 条 Olist 公开电商订单和 99,224 条评价，把订单事件展开为带系统订单状态、7 类工单、售后类型、处理角色和转人工标记的服务事件表，并聚合到 12 个商品分组；进一步拆解履约阶段耗时，用卡方检验、Cramér's V 和优势比验证延迟与差评的关联；经理仪表盘直接展示；数据来源、行数、字节数和 SHA-256 全部可复核，不是模拟数据

## 🏗️ 系统架构

```
客户登录 ──▶ 聊天式 AI 客服
                 │
                 ▼
        ┌────────────────┐
        │  分类器          │  大模型分类（7 类 + 情绪 + 多诉求）
        │  输出类别+置信度  │
        └───────┬────────┘
                │
                ▼
        ┌────────────────┐     投诉/极端情绪/多诉求 或
        │  路由 Router     │──▶  置信度<0.85/退款纠纷 ──▶ 转人工（客服后台）
        └───────┬────────┘
                │ 可自动处理
                ▼
   场景化 Skill 召回（Top 3）
                │
                ▼
   Transformer Agent 工具调用 + RAG 知识库
  (物流/商品/发票/退货/售后)
                │
                ▼
        中心式多 Agent 调度
        main_agent ──JSON──▶ 专业子 Agent
        (唯一写黑板)        (只读黑板，禁止互调)
                │
                ▼
                ├── MCP Client Adapter ──▶ business_mcp（订单/物流/退款只读工具）
                │                              │
                │                              └── MySQL（按当前用户归属过滤）
                │
                ▼
        ┌────────────────┐
        │ MySQL 落库 + 日志 │
        └────────────────┘
```

## 📁 项目结构

```
ai_ticket_system/
├── app/                    # 核心业务代码
│   ├── main.py             # Web 入口（登录/聊天/后台 + API）
│   ├── config.py           # 配置读取 + 日志初始化
│   ├── auth.py             # 登录鉴权、会话管理、密码哈希
│   ├── categories.py       # 7 类工单定义 + 路由规则
│   ├── llm.py              # DeepSeek 大模型调用封装
│   ├── classifier.py       # 工单自动分类
│   ├── router.py           # 条件路由（核心业务流程）
│   ├── responder.py        # 闲聊回复（问候 / 寒暄 / 自我介绍）
│   ├── rag.py              # Qdrant/Chroma 检索（bge 向量 + CrossEncoder 精排）
│   ├── vector_store.py     # Qdrant 主库与 Chroma 降级适配层
│   ├── ocr.py              # RapidOCR 本地图片文字识别
│   ├── db.py               # MySQL 数据存储（工单 + 用户）
│   ├── mcp_client.py       # MCP 工具发现、schema 转换、调用和降级
│   ├── multi_agent.py       # 中心式多 Agent、JSON 协议和共享黑板
│   ├── document_ingest.py  # PDF / DOCX / Markdown / TXT 文档提取与校验
│   ├── schemas.py          # 接口数据模型
│   ├── metrics.py          # 效果指标统计
│   └── insights.py         # 数据分析产物只读加载（mtime 缓存 + 降级）
├── analysis/               # 数据分析模块（独立于 Web，pandas / matplotlib）
│   ├── dataset.py          # 数据源清单、下载 URL、行数 / 字节数 / SHA-256
│   ├── etl.py              # 清洗、评价去重、主品类、延迟字段
│   ├── service_mapping.py  # 外部状态/品类/订单事件 → 本系统业务口径
│   ├── events.py           # 订单事件 → 系统服务事件表（售后类型/角色/转人工）
│   ├── metrics.py          # 总览、延迟影响、月度、商品分组、工单事件、地区
│   ├── charts.py           # 分析图表
│   └── report.py           # Markdown 报告 + insights.json
├── prompts/                # 提示词（分类 / 回复 / 统计 / 复盘）
├── templates/              # 前端页面
│   ├── login.html          # 登录页
│   ├── register.html       # 注册页
│   ├── forgot_password.html # 忘记密码页
│   ├── index.html          # 聊天式客服界面
│   ├── admin.html          # 系统管理员后台
│   ├── manager.html        # 经理运营仪表盘
│   └── staff.html          # 客服工作台
├── static/                 # 前端样式与脚本（深空玻璃拟态主题）
│   ├── style.css
│   ├── login.js / register.js / forgot_password.js / app.js / admin.js / manager.js
├── data/                   # 数据文件
│   ├── faq.md              # FAQ 知识库（RAG 种子数据，28 条）
│   ├── chroma/             # 向量数据库（运行生成，已 gitignore）
│   └── external/olist/     # 真实公开数据分析数据源
│       ├── manifest.json   # 7 个 CSV 的行数 / 字节数 / SHA-256
│       ├── README.md       # 来源、许可证、复核方式
│       └── processed/      # insights.json（预计算产物，提交）
├── reports/                # 数据分析报告
│   └── market-insights/    # report.md + figures/*.png
├── docs/                   # 模块设计与说明文档
│   └── data-analysis-module.md
├── scripts/                # 独立脚本
│   ├── seed_faq.py         # 初始化知识库
│   ├── gen_tickets.py      # 生成模拟工单
│   ├── run_demo.py         # 端到端演示
│   ├── analyze.py          # 批量统计
│   ├── review_errors.py    # 错例复盘
│   ├── fetch_market_data.py    # 下载并校验公开电商数据
│   └── build_market_insights.py # 生成 analysis 产物
├── images/                 # README 页面截图
├── tools/                  # 本机专用隧道脚本
├── logs/                   # 系统日志（运行生成，已 gitignore）
├── mcp_servers/            # 本地 MCP Server（stdio）
│   └── business_server.py  # 订单 / 物流 / 退款只读工具
├── requirements.txt        # Web 运行依赖
├── requirements-analysis.txt  # 数据分析依赖（pandas / matplotlib，仅离线）
├── run.py                  # 一键启动
├── .env.example            # 配置示例
└── README.md
```

## 📚 项目迭代记录

项目的每次功能迭代都会记录目标、根因、核心改动、验证结果和遗留问题：

- [任务总结.md](任务总结.md)：快速查看完整迭代总账，适合项目回顾和面试准备
- [任务总结模板.md](任务总结模板.md)：新增任务时使用的固定格式
- [解决日记.md](解决日记.md)：查看用户问题、排查过程和解决方案
- [task_plan.md](task_plan.md)：查看当前阶段和后续任务

## 🚀 快速开始

### Docker Compose 部署

已安装 Docker Desktop 时，可以直接启动应用、MySQL 和 Redis：

```bash
docker compose up -d --build
```

启动完成后访问 **http://127.0.0.1:8000**。首次启动会自动创建数据库表和演示账号，
持久化数据保存在 Docker volumes 中；查看状态或日志：

```bash
docker compose ps
docker compose logs -f app
```

Compose 默认使用开发密码和演示数据，仅适合本地验收。生产部署前请在项目根目录 `.env`
中设置 `MYSQL_ROOT_PASSWORD`、`APP_MYSQL_PASSWORD`、`DEEPSEEK_API_KEY`，并将
`DEMO_DATA_ENABLED=false`、`SESSION_COOKIE_SECURE=true`；密钥不会写入镜像。

停止服务但保留数据：

```bash
docker compose down
```

### 本地 Python 部署

### 离线路由评测

项目内置一套不依赖真实大模型、MySQL 和向量模型的路由测试集，用来回归检查闲聊、RAG、个人数据查询、分类路由、转人工和故障降级：

```bash
python scripts/evaluate_router.py
```

测试样例位于 `data/eval_router_cases.jsonl`。需要查看每条样例的完整结果和 `route_trace` 时运行：

```bash
python scripts/evaluate_router.py --json
```

### 独立工单分类评测

分类评测直接调用 `app.classifier.classify()`，不经过 RAG、缓存或订单查询，也不连接数据库。
配置好 `.env` 中的 `DEEPSEEK_API_KEY` 或兼容服务的 `LLM_*` 后运行（会产生模型调用费用）：

```bash
python scripts/evaluate_classifier.py --output logs/classifier-report.json
```

测试集在 `data/eval_classifier_cases.jsonl`：56 条手工编写的边界样例，每类 8 条，包含
退款进度与纠纷、故障退货与维修、否定投诉、普通不满、独立多诉求和上下文承接。
`expected.category` 是按项目的 7 类约定人工定义的标签，普通退款进度仍归“商品咨询”；
独立多诉求选明确优先的业务类别并设置 `multi_intent=true`，供当前路由先澄清。
这份小型样例集用于边界回归，不能代替真实工单的独立验证集或作为微调效果证明。
Few-shot 提示词示例与评测文本分开维护；后续训练时按客户/会话隔离训练集与验证集，避免相似工单泄漏。

报告包括总体准确率、每类 Precision/Recall/F1（Recall 表示该真实类别中分对的比例）、
Macro-F1、混淆矩阵、情绪/多诉求准确率、错误明细和置信度阈值扫描。调用失败也计入总样本数，
不会被跳过后抬高准确率。退出码 1 表示调用失败，2 表示输入/配置错误；类别错分在报告中列出，不设统一达标线。

保存报告后可以离线重放，重新查看指标与阈值，无需再次调用模型：

```bash
python scripts/evaluate_classifier.py --predictions logs/classifier-report.json
# --json 输出完整 JSON；--file 指定其他人工标注的 JSONL 评测集。
```

阈值表给出“置信度达到阈值的样本比例”和“这些样本的分类准确率”，不代表全链路的自动处理率。
当前路由对低置信度先澄清，并另行判断极端情绪、多诉求及人工类别；旧版 `tune_threshold.py`
把低置信度当成转人工的模拟不适用于当前路由，请使用独立分类评测报告检查分类阈值。
应在真实且包含模糊请求的验证集上权衡采纳率和错误数后再修改 `CONFIDENCE_THRESHOLD`，
模型自报的 confidence 不是已校准概率。报告保存模型名、提示词和测试集 SHA-256，便于比较不同版本。

2026-10-14 使用 `deepseek-chat` 对同一份 56 条样例各运行一次：

| 指标 | 旧版本 | 新版本 |
| --- | --- | --- |
| 分类准确率 | 53/56（94.64%） | 56/56（100%） |
| Macro-F1 | 0.9489 | 1.0000 |
| 多诉求识别 | 55/56 | 56/56 |
| 已标注情绪 | 8/10 | 9/10 |
| 已标注情绪强度 | 6/8 | 7/8 |
| 模型调用失败 | 0 | 0 |

完整预测可用 `python scripts/evaluate_classifier.py --json` 重新生成，不再保留一次性评测日志。
旧版的 3 个分类错误均为普通多诉求被归为人工处理工单。新版仍有一条“强烈要求退货”
被判为中性情绪；该条业务分类正确。这是小型边界集的一次运行结果，尚未证明真实工单的泛化提升。
本次不调整现有阈值；后续用真实工单和更多模糊请求验证后再选阈值。

### 客服回复边界评测

回复评测直接使用当前闲聊/Agent 提示词生成最终文本。Agent 样例先提供固定的工具调用与结果，
不连接订单数据库，不执行取消、退款、维修登记等操作。它只检查最终回复，不覆盖工具选择、
知识库召回、路由、场景 Skill 上下文或整条客服链路。

配置好 `.env` 中的模型配置后运行（会产生模型调用费用）：

```bash
python scripts/evaluate_replies.py --output logs/replies-report.json
# 离线重放已保存回复，不调用模型
python scripts/evaluate_replies.py --predictions logs/replies-report.json
```

`data/eval_reply_cases.jsonl` 包含 28 条人工编写的合成边界样例（8 条闲聊、20 条 Agent），
覆盖问候收尾、政策条件、退款时限、订单查无记录、上下文追问、未执行操作、隐私和指令注入。
每条包含 `id`、`mode`（`chat`/`agent`）、`text`，可选 `history`，以及 Agent 的
`tool_results`（工具名 `name`、参数 `arguments`、返回文本 `content`）。
`checks` 定义正则 `require`/`forbid` 或长度上限 `max_chars`，`review` 是人工复核要点；
这些断言和复核要点不会发给模型。`--file` 可指定其他 JSONL 测试集，`--json` 输出完整报告。

报告按 grounded（事实边界）、actionable（下一步）、empathy（安抚）、context（上下文）、
privacy（隐私）、style（表达）统计断言通过率。一条样例须通过所有断言才算通过；
空回复、异常、截断或未完成的工具调用都计入总数。退出码 1 表示生成失败，2 表示输入/配置错误；
断言失败会列出明细，但不设统一达标线。这是规则检查，不能把通过率当作主观质量评分。

报告保存原始回复、模型名、温度、提示词/测试集/评测脚本 SHA-256，供版本对比与人工复核。
如果修正了误判的断言，可用同一批原始回复重新评分：

```bash
python scripts/evaluate_replies.py --predictions logs/replies-report.json --rescore --output logs/replies-rescored.json
```

默认重放要求整个样例一致。显式 `--rescore` 仅允许改变 `checks` 和 `review`，
问题、历史和工具结果仍须完全一致；报告保留源测试集哈希。比较版本时应使用相同断言，
并检查模型与采样配置一致，不能只对某个版本修改规则或重试失败样例。
合成样例的规则通过也可能漏掉虚构入口、不必要索取信息或不自然的措辞，应逐条人工复核，
再用按客户/会话隔离的真实验证集验证；当前结果不作为微调收益或真实客服效果证明。

2026-10-14 使用 `deepseek-chat` 对旧提示词和最终提示词进行完整生成评测：

| 指标 | 旧提示词 | 最终提示词 |
| --- | --- | --- |
| 全部断言通过的样例 | 24/28（85.71%） | 28/28（100%） |
| 事实边界断言 | 17/20 | 20/20 |
| 下一步断言 | 16/18 | 18/18 |
| 模型生成失败 | 0 | 0 |

原始回复与检查结果可用 `python scripts/evaluate_replies.py --json` 重新生成，不再保留一次性评测日志。
开发中修正了把否定承诺误判为承诺等规则误判；旧回复未重新生成，使用 `--rescore`
按最终规则重新评分，前后报告的测试集/评测脚本哈希、模型名和温度一致。
中间提示词也曾评测并经人工复核修订，上表使用最终提示词的一轮完整结果。
这些样例参与了改进过程，属于回归集，不能视为独立验证集。

旧版出现未执行却声称已转人工、承诺直接登记维修，以及取消订单时输出内部工具标记。
最终提示词的这轮回复未再出现上述问题，也未再索取下单账号信息。
人工复核仍发现人为损坏维修和取消订单的回复建议进入订单详情页申请，
但对应工具结果未提供该入口；规则未检出这类问题。当前改进不能保证回复完全遵守事实边界，
上线效果还需补充真实流程依据、独立样例和人工复核。

发布前可以运行完整的本地检查：

```bash
python -m compileall -q app analysis scripts tests
python scripts/evaluate_router.py
python scripts/check_release.py
python -m pytest -q
```

仓库已配置 GitHub Actions。推送到 `main` 或创建 Pull Request 时，CI 会自动执行 Python 编译检查、离线路由评测和全量测试；这些步骤不需要真实 LLM、MySQL 或 Qdrant。

### 1. 安装依赖

```bash
pip install -r requirements.txt
# 可选：本地启用中文语义模型和 RapidOCR（Vercel 部署不需要）
pip install -r requirements-ml.txt
```

### 2. 配置环境变量

复制 `.env.example` 为 `.env`，填入 DeepSeek API 密钥和 MySQL 连接信息：

```bash
# Windows
copy .env.example .env
# Linux / macOS
cp .env.example .env
```

编辑 `.env`：

```ini
# DeepSeek 大模型
DEEPSEEK_API_KEY=sk-你的密钥
DEEPSEEK_MODEL=deepseek-chat
DEEPSEEK_BASE_URL=https://api.deepseek.com

# 可选：切换到 Ollama / vLLM 等 OpenAI 兼容服务
# LLM_MODEL=qwen2.5:7b
# LLM_BASE_URL=http://127.0.0.1:11434/v1
# LLM_API_KEY=

# MySQL 数据库（需先创建好 MySQL 服务）
MYSQL_HOST=localhost
MYSQL_PORT=3308
MYSQL_USER=root
MYSQL_PASSWORD=你的数据库密码
MYSQL_DB=ai_ticket

# 分类置信度阈值
CONFIDENCE_THRESHOLD=0.85

# MCP 只读业务工具（默认开启；失败时自动使用内置工具）
MCP_ENABLED=true
MCP_TIMEOUT_SECONDS=8
```

`LLM_*` 配置优先级高于旧版 `DEEPSEEK_*` 配置，模型调用接口保持 OpenAI
`/chat/completions` 兼容格式。开发环境可以使用本地 Ollama/vLLM，生产环境
仍可继续使用 DeepSeek；图片识别还可通过 `VISION_*` 单独指定视觉模型。

> 密钥申请：https://platform.deepseek.com
> 数据库会由程序自动创建（`ai_ticket` 库 + `tickets`/`users` 表）。

### 3. 初始化知识库（RAG）

```bash
python scripts/seed_faq.py
```

> 使用中文语义向量模型 **BAAI/bge-small-zh-v1.5**（安装 `requirements-ml.txt` 后首次运行自动下载，走 hf-mirror 镜像，国内友好）；模型不可用或未安装时自动回退本地哈希向量化兜底，保证服务不中断。Vercel/Serverless 请只安装基础的 `requirements.txt`，避免把 PyTorch/CUDA 打进函数包。

默认流程为「向量召回 Top10 → 本地 **bge-reranker-base** 精排 Top3」；精排模型未缓存或不可用时自动按向量距离排序。已有 Chroma 数据可在 Qdrant 启动后迁移：

```bash
python scripts/migrate_chroma_to_qdrant.py
```

图片上传会先经过安全校验，再用 RapidOCR（安装 `requirements-ml.txt` 后启用）提取图片文字并与视觉模型结果一起进入工单分类和 RAG；OCR 或视觉模型不可用时仍保留原有人工降级。

### 4. 启动系统

```bash
python run.py
```

打开浏览器访问 **http://127.0.0.1:8000**，自动跳转到登录页。

### 5. Vercel 部署

Vercel 只安装基础 `requirements.txt`，不会打包本地语义模型、PyTorch 或 RapidOCR，
因此可避免函数包超过 500 MB。请在 Vercel 项目 **Settings → Environment Variables**
配置生产环境变量：

```ini
DEEPSEEK_API_KEY=你的密钥
MYSQL_HOST=公网 MySQL 地址
MYSQL_PORT=3306
MYSQL_USER=数据库用户
MYSQL_PASSWORD=数据库密码
MYSQL_DB=ai_ticket
QDRANT_ENABLED=false
DEMO_DATA_ENABLED=false
SESSION_COOKIE_SECURE=true
```

如果使用云端 Qdrant，将 `QDRANT_ENABLED` 设为 `true`，并同时配置
`QDRANT_URL` 和 `QDRANT_API_KEY`。Vercel 的文件系统不可持久化，不能把本地
MySQL、Chroma 或项目目录当作生产数据库；应用会把临时日志和 Chroma 回退数据写入 `/tmp`。

## 🔐 演示账号

首次启动会自动创建演示账号（密码均为 `123456`）：

| 账号 | 密码 | 角色 | 用途 |
|------|------|------|------|
| `user` | `123456` | 客户 | 登录聊天界面，体验 AI 客服；有 4 条演示订单 |
| `demo_user` | `123456` | 客户 | 验证多用户订单隔离；有 4 条演示订单 |
| `admin` | `123456` | 系统管理员 | 管理账号、密码、角色和权限 |
| `manager` | `123456` | 经理 | 查看人工处理效果仪表盘 |
| `agent` | `123456` | 客服 | 登录客服工作台，处理转人工工单 |

首次启动会自动写入 2 个客户共 8 条幂等演示订单和 4 条实体画像事实，覆盖待发货、已发货、已完成、已退货、已取消、物流中和退款处理中等状态。已有数据库也可以手动执行：

```bash
python scripts/seed_demo_data.py
```

演示数据由 `DEMO_DATA_ENABLED=true` 控制；生产环境建议关闭，关闭后不会自动创建演示账号和订单。

### 企业部署基础配置

配置 `REDIS_URL` 后，登录会话会保存到 Redis，实时转人工事件通过 Redis Pub/Sub
跨应用进程广播；未配置时仍可使用单机内存模式。数据库默认使用有界连接池，
可通过 `DB_POOL_SIZE` 和 `DB_POOL_TIMEOUT_SECONDS` 调整。每个 HTTP 响应都会返回
`X-Request-ID`，可用来关联应用日志和前端报错。开发环境可执行
`pip install -r requirements-dev.txt`，再运行 `pytest`；现有 `unittest` 回归也可继续使用。

大模型调用默认使用 4 个 worker 和 32 个排队位。`LLM_REQUEST_TIMEOUT_SECONDS`
控制单次上游请求时限，`LLM_TOTAL_TIMEOUT_SECONDS` 控制一次任务总时限；408、429
和 5xx 等瞬时错误会按 `LLM_MAX_RETRIES` 做指数退避重试，连续失败达到
`LLM_CIRCUIT_FAILURE_THRESHOLD` 后暂时熔断。队列满、超时或熔断时，现有路由会
自动将工单转人工，不向客户返回 500。

## 🧪 端到端演示（可选）

生成模拟工单并跑通完整流程，输出核心指标：

```bash
python scripts/gen_tickets.py   # 生成模拟工单
python scripts/run_demo.py      # 跑 20 张，打印分类准确率 / 自动处理率 / 平均耗时
```

## 📈 真实数据分析模块

项目要求“不能纯做软件，必须包含一个专门的数据分析模块，且数据来源必须真实”。本模块使用
**Olist 巴西电商公开数据集**（2016-09 ~ 2018-10，99,441 笔订单、99,224 条评价），分析
交付延迟、差评、商品分组风险和旺季规律。外部字段统一经 `analysis/service_mapping.py`
映射到本系统的订单状态、12 个商品分组和 7 类工单关联信号，再把结论回流到 AI 客服的
路由、知识库和坐席配置；仪表盘不展示巴西州名等无关业务背景。分析进一步拆解履约阶段
（审批 / 交运 / 运输），并用卡方检验、Cramér's V 和优势比验证延迟与差评的关联强度。

### 数据来源与真实性

| 项目 | 内容 |
| --- | --- |
| 数据集 | Brazilian E-Commerce Public Dataset by Olist |
| 公开仓库 | https://github.com/olist/work-at-olist-data |
| 原始发布页 | https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce |
| 许可证 | 镜像 MIT；Kaggle 数据页 CC BY-NC-SA 4.0（仅学习/非商业） |
| 核验记录 | [data/external/olist/manifest.json](data/external/olist/manifest.json)（7 个文件、547,664 行、63,706,319 字节、逐文件 SHA-256） |
| 说明文档 | [data/external/olist/README.md](data/external/olist/README.md) |

原始 CSV 约 64 MB，不提交 Git；提交的是来源清单和预计算结果。任何人都可以重新下载并复核哈希。

### 运行方式

```bash
pip install -r requirements-analysis.txt
python scripts/fetch_market_data.py           # 下载并校验；已有文件先核对再跳过
python scripts/build_market_insights.py       # ETL + 指标 + 图表 + 报告
python scripts/fetch_market_data.py --verify-only  # 只校验已有文件
```

产物：

- `data/external/olist/processed/insights.json`：经理仪表盘读取的聚合指标（约 63 KB）。
- [reports/market-insights/report.md](reports/market-insights/report.md)：完整中文分析报告。
- `reports/market-insights/figures/*.png`：延迟、商品分组、工单信号、履约阶段、月度趋势等 7 张图表。
- 经理登录后，仪表盘底部“08 / SERVICE ANALYTICS”展示 KPI、系统订单状态分布、延迟影响与
  卡方检验、售后热点商品分组、履约阶段耗时、评价提交时延、系统服务事件表
  （工单分类/售后类型/处理角色/转人工）、月度趋势和来源信息。

### 真实数据结论（2026-11-30 运行）

| 指标 | 结果 |
| --- | ---: |
| 订单数 | 99,441 |
| 平均评分 | 4.086 / 5 |
| 差评率（≤2 分） | 14.69% |
| 延迟交付率 | 6.77%（6,534 单） |
| 严重延迟率（≥8 天） | 2.97%（2,862 单） |
| 延迟 ≥15 天订单差评率 | 78.35% |
| 准时/提前订单差评率 | 9.27% |
| 延迟 × 差评卡方检验 | χ²=15,059.39，p<0.001，Cramér's V=0.396，OR=16.25（95% CI 15.37–17.18） |
| 履约阶段占比 | 交运到签收占中位总时长 75.9%，审批 0.2%，卖家交接 19.6% |
| 延迟订单运输耗时 | 中位 26.2 天，准时订单 6.95 天（3.77 倍） |
| 评价提交时延 | 中位 40.21 小时，24 小时内 24.6% |
| 旺季 | 2017-11（7,544 单，完整月份均值的 1.52 倍） |

结论用于确定客服优先级：物流查询与人工处理工单优先分流、按商品分组差评榜补充 FAQ、
高延迟区域配置送达话术、旺季前扩容。服务事件表的数字是关联事件，不是系统实际工单量；
延迟与差评是相关关系，不是因果；数据为巴西市场，绝对值不能直接外推到中国。

### 工程约束

- **依赖隔离**：pandas / numpy / matplotlib 只在 `requirements-analysis.txt`，不进入 Web 和
  Vercel 运行包；`app/insights.py` 只用标准库读取 JSON。
- **可复现**：下载 URL、行数、字节数和 SHA-256 固定，脚本无随机性。
- **可降级**：产物缺失或损坏时接口返回 `available=false`，页面提示“数据未生成”，不影响其他功能。
- **设计文档**：[docs/data-analysis-module.md](docs/data-analysis-module.md)。

## 📡 API 接口

| 方法 | 路径 | 是否需要登录 | 说明 |
|------|------|------------|------|
| POST | `/api/login` | 否 | 登录，由服务端设置 HttpOnly 会话 Cookie |
| POST | `/api/register` | 否 | 注册普通客户账号并设置 HttpOnly 会话 Cookie |
| POST | `/api/password-reset/request` | 否 | 使用已绑定手机号申请密码重置验证码 |
| POST | `/api/password-reset` | 否 | 校验一次性验证码并修改密码 |
| POST | `/api/logout` | 是 | 登出 |
| GET  | `/api/me` | 是 | 当前用户信息 |
| GET  | `/api/profile` | 是 | 当前用户的实体画像事实卡片 |
| PUT | `/api/profile/{id}` | 是 | 手工修正并确认一条画像事实 |
| DELETE | `/api/profile/{id}` | 是 | 删除当前用户的一条画像事实 |
| POST | `/api/tickets` | 是 | 发送客服消息 / 提交工单 |
| POST | `/api/tickets/multimodal` | 是 | 上传图片并识别后提交工单 |
| GET  | `/api/tickets` | 是 | 工单列表 |
| GET  | `/api/tickets/{id}` | 是 | 工单详情 |
| GET  | `/api/escalations` | 是（仅 agent） | 升级工单列表 |
| POST | `/api/escalations/{id}/reply` | 是（仅 agent） | 发送人工回复并保持人工接管 |
| POST | `/api/escalations/{id}/resolve` | 是（仅 agent） | 标记已处理 |
| GET  | `/api/admin/agent-runs` | 是（仅 admin） | 多 Agent 运行摘要 |
| GET  | `/api/admin/agent-runs/{task_id}` | 是（仅 admin） | 单次运行的脱敏 JSON 轨迹 |
| GET  | `/api/knowledge-documents` | 是（仅 admin） | 已索引文档来源和文本块数量 |
| POST | `/api/knowledge-documents` | 是（仅 admin） | 上传并索引 PDF / DOCX / Markdown / TXT |
| GET  | `/api/metrics` | 是（仅 manager） | 核心指标 |
| GET  | `/api/insights/market` | 是（仅 manager） | 基于真实公开电商数据的运营洞察（预计算产物） |
| GET  | `/health` | 否 | 健康检查 |

人工接管规则：客户工单处于 `escalated`、`in_progress` 或 `waiting_customer` 时，客户后续文字/图片会追加到原工单消息线程，不会再次调用 AI；坐席通过 SSE 的 `customer_message` 事件实时收到补充内容。人工提交回答后工单变为 `resolved`，客户下一条新问题才会重新进入 AI 流程。

注册页为 `/register`，忘记密码页为 `/forgot-password`。注册账号永远由服务端创建为 `customer`，不会接受前端传入的角色。密码重置使用已核验手机号的一次性验证码，挑战在服务端保存摘要并限制有效期、错误次数和重复消费；演示模式返回测试码，生产环境应接入短信或邮件服务。

### 登录 + 提交工单示例

```bash
# 1. 登录并保存服务端会话 Cookie
curl -c cookies.txt -s -X POST http://127.0.0.1:8000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"user","password":"123456"}'

# 2. 发送一条客服消息
curl -X POST http://127.0.0.1:8000/api/tickets \
  -b cookies.txt \
  -H "Content-Type: application/json" \
  -d '{"ticket_text": "我的快递三天没更新物流了，帮我查查"}'

# 3. 上传图片（需配置 VISION_MODEL）
curl -X POST http://127.0.0.1:8000/api/tickets/multimodal \
  -b cookies.txt \
  -F "text=这个商品看起来有问题，请帮我看看" \
  -F "image=@product.jpg"
```

图片识别使用兼容 OpenAI 图片消息格式的视觉模型，通过 `VISION_MODEL`、`VISION_BASE_URL` 和
`VISION_API_KEY` 配置。图片不会写入数据库；识别摘要会与用户文字一起进入工单。未配置或调用失败时，
带文字的请求继续按文字处理，纯图片请求自动转人工。

## 📊 指标说明

| 指标 | 计算方式 | 说明 |
|------|----------|------|
| 分类准确率 | 分类正确数 / 有真实标签工单数 | `scripts/run_demo.py` 跑 20 条模拟工单后打印 |
| 自动处理率 | 自动处理工单数 / 工单总数 | 同上，随模拟数据分布变化 |
| 平均耗时 | 平均每张工单处理耗时 | RAG 命中毫秒级；分类 + 转人工约 1 秒 |

## 🧠 设计说明（答辩重点）

- **为什么用 MySQL 而不是 SQLite**：工单系统需要持久化、多用户并发读写，MySQL 更适合生产环境
- **为什么用 bge-small-zh 语义向量 + 哈希兜底**：chromadb 默认的 MiniLM 模型需要从国外下载、国内网络常超时；改用中文语义模型 bge-small-zh（走 hf-mirror 镜像）保证同义改写也能检索到，同时保留本地哈希向量化作为离线兜底，网络异常也不中断服务
- **RAG 如何防幻觉**：回复提示词强制「只依据检索到的知识库内容回答，知识库没有的就说没有」，避免模型编造
- **为什么转人工**：退款纠纷、投诉等涉及资金/情绪的工单，AI 直接处理有风险，必须转人工——这是「AI 客服 + 人工兜底」的关键设计
- **实体画像记忆**：客服回复完成后，由有界后台线程异步提取客户明确表达的设备、偏好、称呼和售后事实，写入 MySQL 事实卡片；后续 Agent 按场景召回主体事实，订单和工单则从权威业务表实时读取，避免无关偏好和过期状态污染上下文
- **持久化多轮记忆**：当前会话最近 12 轮消息保存到 MySQL，服务重启后可恢复；客户开启新对话时切换会话并清理旧上下文，数据库异常时自动回退进程内记忆
- **知识库运营**：管理员可在后台新增、编辑、停用和恢复 FAQ，保存后实时同步向量库；经理和客服没有知识库写权限
- **知识库审计**：FAQ 每次变更保存内容快照、操作者和时间，管理员可查看单条知识的历史版本；人工回复回流也会记录客服来源
- **为什么做 Skills 分层**：Transformer 负责语言理解和工具决策，`app/skills.py` 负责候选收缩；当前按规则只暴露 Top 3 Skill，后续可在这一层替换为向量召回和 reranker
- **为什么接入 MCP**：MCP 把业务工具统一成可发现、可替换的协议接口。当前只迁移只读订单域，用户身份由服务端注入并继续经过数据库归属过滤；调用失败自动回退，避免 MCP 故障影响客服主链路
- **为什么数据分析要独立成模块**：pandas / matplotlib 体积大，不能塞进 Vercel 函数包；真实数据也不该在每次请求时重算。因此把 ETL 和分析放在离线 `analysis/` 包，Web 只读预计算的 `insights.json`，并通过 SHA-256 和 manifest 证明数据真实、可复现
- **真实数据如何指导客服**：延迟 ≥8 天的订单差评率显著高于准时订单，所以物流查询和人工处理工单应优先转人工；商品分组差评榜决定 FAQ 补充顺序；旺季订单倍数为排班和扩容提供量化依据。外部口径统一映射到本系统状态和 7 类工单，关联信号不冒充实际工单量。这些结论来自真实公开数据，而不是为演示编造的数字

### MCP 冒烟测试

安装依赖后，可以直接检查 Server 是否能启动并发现工具：

```bash
python -c "from app import mcp_client; print([t['function']['name'] for t in mcp_client.list_tools('user', {'list_my_orders', 'query_order', 'query_logistics', 'check_refund'})])"
```

预期输出包含 `list_my_orders`、`query_order`、`query_logistics`、`check_refund`。`MCP_USERNAME` 不会出现在模型工具参数中；高风险的 `cancel_order` 暂不通过 MCP 暴露。

## 📄 License

[MIT](LICENSE)
