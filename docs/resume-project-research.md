# AI 客服工单自动化系统：简历项目事实核验

> 核验基线：`main@ca20f79`（2026-09-11）  
> 核验日期：2026-09-12  
> 一手来源：当前仓库代码、测试、README、Git 历史  
> 目的：为中文简历项目经历提供真实、可追问、可复现的事实。本文不把默认配置、Mock 样例或 README 宣传语包装成线上指标。

## 1. 结论摘要

### 项目定位

这是一个面向电商客服场景的 AI 工单系统，覆盖“用户登录与会话 -> 对话受理 -> 工单分类/规则路由 -> FAQ RAG 或 Agent 工具查询 -> 高风险问题转人工 -> 坐席接单/回复/转派/办结 -> 知识回流与运营指标”的完整链路。仓库 README 对该闭环有明确描述，当前实现也有对应入口与状态流转。

- 项目定位与主流程：`README.md:1-7`
- 工单入口及落库：`app/main.py:845-943`、`app/router.py:1113-1150`、`app/router.py:1501-1503`
- 人工工作台闭环：`app/main.py:1004-1018`、`app/main.py:2036-2175`
- 经理指标聚合：`app/metrics.py:16-62`、`app/metrics.py:107-157`

### 推荐项目名称

**AI 客服工单自动化与售后协同系统**

比“AI Agent 项目”更准确，因为仓库的主要价值不是单独调用大模型，而是把分类、知识检索、实时业务查询、人工接管、售后幂等和审计串成业务闭环。

### 推荐时间范围

Git 历史从 2026-08-14 的 `3f144bb`（v1.0 基线）持续到 2026-09-11 的 `ca20f79`（售后闭环），共 35 个提交。简历可写为 **2026.08-2026.09**；若实际投入时间不同，应以本人真实经历为准。

### 可直接使用的量化事实

| 事实 | 数字 | 性质 | 证据 |
| --- | ---: | --- | --- |
| 标准工单分类 | 7 类 | 代码事实 | `app/categories.py:8-15` |
| 中心式专业 Agent | 5 个 | 代码事实 | `app/multi_agent.py:162-197` |
| 场景化 Skill | 10 个 | 代码事实 | `app/skills.py:22-73` |
| MCP 只读业务工具 | 4 个 | 代码事实 | `mcp_servers/business_server.py:52-161` |
| 售后业务类型 | 4 类：取消、退货、退款、维修 | 代码事实 | `app/after_sale.py:13-22`、`app/after_sale.py:57-62` |
| 角色 | 4 类：admin、manager、agent、customer | 代码事实 | `app/auth.py:28`、`app/auth.py:111-142` |
| 客服账号级操作权限 | 5 项 | 代码事实 | `app/auth.py:68-76` |
| FastAPI 路由装饰器 | 76 个 | 代码统计，包含页面、API 和微信入口 | `app/main.py` |
| MySQL 建表定义 | 16 张表 | 代码统计 | `app/db.py:21-279` |
| FAQ 种子数据 | 28 条 | 数据资产事实 | `data/faq.md:6-87` |
| 自动化测试 | 21 个测试文件、224 项测试 | 仓库统计 + 实测 | `tests/`、`pytest.ini:1-3` |
| 当前本机全量回归 | 224 passed，另有 2 subtests passed | 2026-09-12 实测 | `python -m pytest -q` |
| 离线路由回归集 | 16/16 通过 | 2026-09-12 实测；使用固定 Mock，不是真实模型准确率 | `data/eval_router_cases.jsonl`、`scripts/evaluate_router.py:39-113` |
| RAG/守卫评测集 | 23 条：16 条 FAQ + 7 条守卫 | 数据资产事实 | `data/rag_eval.jsonl`、`app/rag_eval.py:25-145` |
| RAG 本机离线结果 | Recall@5=100%、Precision@1=100%、守卫通过率=100% | 2026-09-12 本地降级环境实测，不能当线上指标 | 详见第 7 节 |
| Git 提交 | 35 个 | Git 历史事实 | `git rev-list --count HEAD` |
| Git 跟踪文件发布检查 | 130 个文件通过 | 2026-09-12 实测 | `scripts/check_release.py:31-94` |

不建议在最终简历同时堆出所有数字。优先保留“7 类工单、5 个专业 Agent、10 个 Skill、4 个 MCP 工具、224 项测试、16+23 条离线评测”中的 3-4 个，与具体动作绑定。

## 2. 技术栈核验

### 后端与数据

- Python 3.11、FastAPI、Uvicorn、Pydantic。
- MySQL + PyMySQL，带自建有界连接池和连接探活。
- Redis 用于可选的共享会话、FAQ 共享缓存和跨进程事件广播；不可用时回退到单机内存逻辑。
- Qdrant 作为主向量库，Chroma 作为按调用粒度降级库。

证据：`requirements.txt:4-23`、`app/db.py:287-387`、`app/redis_store.py:16-104`、`app/vector_store.py:161-237`。

### LLM、RAG 与 Agent

- DeepSeek/OpenAI 兼容的 `/chat/completions` 接口，使用 `requests.Session` 复用连接。
- BAAI/bge-small-zh-v1.5 中文向量模型；加载失败时回退字符 n-gram 哈希向量。
- BAAI/bge-reranker-base CrossEncoder 精排；模型不可用时回退词面分数 + 向量距离排序。
- OpenAI function calling 风格工具调用、场景化 Skill 召回、中心式多 Agent、MCP stdio 工具适配。
- RapidOCR + 可选视觉模型处理图片工单。

证据：`app/llm.py:24-29`、`app/llm.py:211-248`、`app/rag.py:43-94`、`app/rag.py:385-409`、`app/rag.py:643-758`、`app/skills.py:1-5`、`app/multi_agent.py:1-5`、`app/mcp_client.py:62-150`、`app/main.py:870-943`。

### 前端与部署

- 前端为原生 HTML/CSS/JavaScript 页面，区分客户、客服、管理员和经理视图。
- Docker Compose 编排应用、MySQL 8.4、Redis 7 和 Qdrant，并为三个基础服务配置健康检查和持久化卷。
- GitHub Actions 在 push/PR 时执行编译检查、离线路由评测和全量测试。

证据：`templates/`、`static/`、`docker-compose.yml:1-92`、`.github/workflows/ci.yml:1-36`。

## 3. 核心架构与业务闭环

### 3.1 分层决策路由

`process_ticket` 不是单一“大模型分类后回复”，而是按照业务确定性优先级分层处理：

1. 统一对手机号、身份证、银行卡和邮箱进行脱敏，再进入模型、数据库和日志边界。
2. 纯服务反馈、取消/退货/退款/维修流程、实时查询、闲聊等先走确定性分支。
3. 个人订单、物流、退款和工单进度绕过 FAQ 缓存，实时查询当前用户数据。
4. 普通知识问题先查 RAG；命中阈值后直接返回 FAQ，不调用 LLM。
5. 仍未处理的问题才调用分类器，在一次 LLM 调用中产出类别、置信度、情绪和多诉求标记。
6. 极端负面、明确投诉/纠纷/转人工，以及退款纠纷/人工处理类别升级人工；多诉求、低置信度和未知类别先澄清。
7. 可自动类别进入 Agent，由场景 Skill 缩小工具集合后执行。

证据：

- 隐私边界：`app/privacy.py:1-39`、`app/router.py:1125-1132`
- 实时查询与 FAQ 隔离：`app/agent.py:444-487`、`app/rag.py:162-167`、`app/rag.py:518-539`
- RAG 直答：`app/router.py:1378-1389`
- 分类输出：`app/classifier.py:24-70`
- 最终路由优先级：`app/router.py:1414-1473`

面试时应准确表述：**当前实现中多诉求和低置信度不是直接转人工，而是先返回澄清问题；只有极端负面、明确人工意图和高风险类别直接升级。**

### 3.2 中心式多 Agent

系统定义 5 个专业 Agent：订单、知识、实时信息、用户画像和通用咨询。`main_agent` 每次只选择一个专业 Agent，并通过 Pydantic 校验的 JSON 协议下发任务、接收结果。

- 子 Agent 之间禁止直接通信，也不能向其他 Agent 分派任务。
- 共享黑板对专业 Agent 可读，但只有主 Agent 可以写；数据库层再次校验 `source_agent == main_agent`。
- 任务创建、分派、拒绝和完成事件写入 MySQL，管理员可以查看脱敏后的运行摘要和详情。
- 黑板写入失败不会阻断客服主链路，属于审计增强而非强依赖。

证据：`app/multi_agent.py:28-61`、`app/multi_agent.py:64-91`、`app/multi_agent.py:162-217`、`app/multi_agent.py:219-276`、`app/db.py:2461-2531`、`app/main.py:451-470`。

这套设计最适合在简历中强调“约束与治理”，不要夸成并行多 Agent。当前代码注释明确写的是“一次任务只选择一个子 Agent”，见 `app/multi_agent.py:200-206`。

### 3.3 Skill 与 MCP 工具边界

场景化 Skill 用轻量规则对 10 个工具能力评分，每轮最多选 Top 3，避免把全部工具暴露给模型。高风险写工具 `cancel_order` 和 `apply_after_sale` 被从模型候选中移除，只允许由路由层的确认流程触发。

MCP Server 提供 4 个只读工具：订单列表、订单状态、物流进度和退款进度。当前用户名由服务端写入 MCP 子进程环境，不作为模型参数；数据库查询再按 `username` 过滤。MCP 工具发现或调用失败时回退同名内置工具。

证据：`app/skills.py:22-73`、`app/skills.py:87-130`、`app/agent.py:21-22`、`app/agent.py:490-537`、`app/mcp_client.py:114-150`、`mcp_servers/business_server.py:1-5`、`mcp_servers/business_server.py:52-161`。

## 4. 权限、安全与审计

### 4.1 身份认证与分权

- 密码使用 bcrypt 随机盐；旧版固定盐 SHA-256 在成功登录后自动升级。
- 企业账号登录包含手机号验证码挑战；验证码只保存摘要，带有效期、失败次数和一次性消费限制。
- 登录成功后只通过 HttpOnly、SameSite=Lax Cookie 下发会话，不在响应体返回 token；Redis 可作为共享会话源，失败时回退本地 TTL 会话。
- 角色分为 admin、manager、agent、customer；管理员、经理边界固定，客服再细分查看、回复、接单、转派、结束 5 项账号级权限。
- 公开注册接口固定创建 customer，不能由前端指定角色。

证据：`app/auth.py:80-108`、`app/auth.py:145-159`、`app/auth.py:197-277`、`app/auth.py:301-375`、`app/auth.py:378-408`、`app/auth.py:429-448`、`app/main.py:165-208`。

测试直接覆盖 bcrypt 随机盐、旧密码升级、会话过期、Redis 会话适配、Cookie 属性、手机号挑战、密码重置、角色强制和角色互斥，见 `tests/test_security.py:22-265`。

### 4.2 用户级资源隔离

订单、工单、反馈和画像等用户资源在服务端/SQL 层绑定当前登录用户名；模型只能选择要查询的标识，不能传入或伪造用户身份。订单查询的关键 SQL 同时限定 `order_id` 与 `username`。

证据：`app/agent.py:8-11`、`app/db.py:530-557`、`app/db.py:1351-1374`、`mcp_servers/business_server.py:81-96`。测试见 `tests/test_security.py:319-354`、`tests/test_mcp.py:161-221`。

### 4.3 审计闭环

- 工单状态变化、人工回复、售后提交/完成和反馈标签写入 `ticket_logs`。
- FAQ 新增、更新、软删除和恢复保存内容快照及操作者，支持查询版本历史。
- 售后执行尝试单独记录 attempt 编号、状态、操作者、结果和错误原因，失败重试不覆盖旧记录。
- 多 Agent 任务轨迹保存到黑板表，管理员接口返回脱敏摘要/详情。

证据：`app/db.py:53-109`、`app/db.py:124-133`、`app/db.py:202-279`、`app/db.py:2105-2141`、`app/db.py:2326-2358`、`app/db.py:2461-2531`。

## 5. 人工协同、实时通信与 SLA

### 人工工单状态流

人工工单支持 `escalated -> in_progress -> waiting_customer -> resolved -> closed`。接单、转派和状态推进通过带前置状态/当前处理人的条件更新实现原子竞争控制：只有未分配的升级工单能被接单，只有当前持有人能转派或推进状态。

证据：`app/db.py:573-601`、`app/db.py:1255-1315`、`app/main.py:2036-2155`。

客户在人工接管期间的补充消息追加到原工单，不再调用 AI；处于 `waiting_customer` 时收到新消息会原子恢复为 `in_progress`。人工回复后保持接管，办结后下一条新问题才重新进入 AI 流程。

证据：`app/db.py:1215-1250`、`app/main.py:845-867`、`app/main.py:2101-2142`、`tests/test_workflow.py:140-245`。

### SSE 实时事件

- `/api/events` 使用 SSE，支持 `Last-Event-ID` 或查询参数游标恢复。
- 事件按服务端会话身份过滤；客服/管理员/经理接收工单事件，客户只接收自己的人工回复和售后更新。
- 进程内使用线程安全有界事件日志；配置 Redis 后通过 Pub/Sub 跨进程广播，Redis 失败时继续本地广播。

证据：`app/main.py:505-558`、`app/events.py:27-130`。8 个事件测试覆盖登录校验、握手、游标推进、手工重连、用户过滤和管理端事件，见 `tests/test_events.py:12-149`。

测试没有浏览器端到端并发连接、网络延迟或吞吐压测，因此不能写“支持 N 个 SSE 并发”或“实时延迟 xx ms”。

### SLA

后台线程定期扫描逾期人工工单，使用 `FOR UPDATE` 和 `sla_breached` 标记避免重复告警，提升为紧急优先级并发布事件；同时可关闭长时间无客户活动的人工会话。

证据：`app/db.py:470-501`、`app/db.py:651-700`、`app/sla.py:16-106`。

默认 SLA 30 分钟、扫描间隔 30 秒、空闲关闭 30 分钟只是可配置默认值，不是线上达成率，见 `app/config.py:51-56`。

## 6. 售后闭环、幂等与失败重试

系统将取消、退货、退款、维修统一建模为售后申请，状态包括信息收集、待确认、处理中、完成、拒绝、取消和失败。写操作不开放给模型自由调用，必须经过订单归属/状态校验和显式确认。

### 幂等机制

1. 以用户、业务类型、订单号和原因归一化后生成 SHA-256 幂等键。
2. `after_sale_requests.request_no` 与 `idempotency_key` 均有唯一约束。
3. 创建申请前使用 `SELECT ... FOR UPDATE` 查重；命中时直接返回原记录。
4. 取消订单将订单状态更新与售后申请写入放在同一事务中。
5. 失败重试复用原申请号，只创建递增的 attempt，不重复建立售后申请。
6. 重试领取通过原状态条件更新，冲突时返回“已被其他坐席领取”。

证据：`app/after_sale.py:221-234`、`app/db.py:239-279`、`app/db.py:1524-1666`、`app/db.py:1734-1790`、`app/db.py:1818-1943`。

测试直接覆盖稳定幂等键、重复退货/取消、草稿复用、部分失败修复、同申请号重试、attempt 递增、失败原因保留和取消事务，见 `tests/test_after_sale.py:19-27`、`tests/test_after_sale_annotation.py:490-595`、`tests/test_after_sale_annotation.py:872-975`、`tests/test_after_sale_annotation.py:1050-1120`、`tests/test_after_sale_annotation.py:1259-1314`。

这是本项目最扎实、最适合面试深挖的业务工程亮点之一。

## 7. RAG、缓存与评测

### 检索链路

- FAQ 默认先向量召回 Top 10，再精排 Top 3；top-1 距离不超过 0.6 才直接回答。
- 文档按默认 420 字符、60 字符重叠切块，并尽量在句号、问号、分号处截断。
- Qdrant 为主存储，Chroma 同步作为降级库；Qdrant 单次操作失败时回退 Chroma。
- 支持 PDF、DOCX、Markdown、TXT 内存解析，原文件不落盘；PDF 上限 100 页，同名来源替换旧块。

证据：`app/config.py:90-114`、`app/rag.py:495-568`、`app/rag.py:724-821`、`app/vector_store.py:161-237`、`app/document_ingest.py:1-85`、`app/rag.py:838-862`。

上述 Top K、距离、块大小和页数都是**默认配置/输入护栏**，不是效果提升数字。

### 多层缓存

FAQ 直接回答路径包含：

1. 规范化问题的进程内 LRU 缓存；
2. Redis 共享缓存；
3. 对已确认 FAQ 与维护问法预热的语义缓存；
4. 未命中后进入向量检索和精排。

缓存默认 TTL 3600 秒、最大 512 条、语义缓存距离阈值 0.22。知识库增删改会清理本地和 Redis FAQ 缓存并重新预热。个人订单/物流/退款等实时问题显式绕过 FAQ 缓存，避免返回陈旧状态。

证据：`app/rag.py:123-230`、`app/rag.py:265-359`、`app/rag.py:435-461`、`app/config.py:45-50`。

测试中“两次请求、1 次缓存命中、命中率 0.5、节省 2 次 LLM”只是人为固定样例，用于验证计数逻辑，不能写成线上缓存命中率或真实节省量，见 `tests/test_rag_pipeline.py:44-62`。

### 离线评测方法

`rag_eval.evaluate` 对 FAQ 样例计算 Recall@K、Precision@1、Precision@K，对实时数据/闲聊/越界问题计算守卫通过率，并在评测期间暂停线上缓存统计，避免污染运营指标。

证据：`app/rag_eval.py:25-52`、`app/rag_eval.py:54-145`、`tests/test_rag_eval.py:8-52`。

### 2026-09-12 本机实测

本次复核使用仓库 28 条 FAQ 构建内存 Chroma 集合，成功加载 `BAAI/bge-small-zh-v1.5`；本地 `bge-reranker-base` 权重不完整，实际按代码降级为“词面 + 向量距离排序”。在 23 条固定评测集上结果为：

- FAQ 样例：16 条；守卫样例：7 条。
- Recall@5：100%。
- Precision@1：100%。
- Precision@3：39.58%。
- 守卫通过率：100%。

这组数字只能写成：**“在 23 条固定离线评测集、本地 Chroma 降级环境下”**。它不是生产 Qdrant + CrossEncoder 的效果，也不是线上真实问法准确率；样本规模较小，不应写成泛化能力证明。

## 8. LLM 并发治理与故障降级

LLM 适配层实现固定 worker + 有界队列、单次请求超时、任务总超时、408/429/5xx 指数退避重试和连续失败熔断。默认参数是 4 个 worker、32 个排队位、单请求 30 秒、任务总时限 45 秒、最多 2 次重试、5 次连续失败后熔断、30 秒后探测恢复。

证据：`app/llm.py:47-118`、`app/llm.py:150-208`、`app/llm.py:211-248`、`app/config.py:129-137`。

测试覆盖 429 重试后成功、队列满立即报过载、连续失败打开熔断以及 OpenAI 兼容本地模型地址，见 `tests/test_llm.py:21-64`。

注意：这些数字都是**默认容量与超时配置**，仓库没有并发压测。可以写“实现有界队列、超时、重试与熔断”，不能写“支持 36 并发”“吞吐提升 xx%”或“可承载 N 万请求”。

## 9. 测试与工程质量

### 当前实测结果

在 Windows / Python 3.11 环境执行：

```text
python -m pytest -q
224 passed, 2 subtests passed in 25.00s
```

测试退出码为 0，同时有 238 条弃用警告，主要来自 PyMySQL `reconnect` 参数和 FastAPI `on_event`。因此可写“224 项自动化回归通过”，但不应声称“零告警”。

另执行：

```text
python scripts/evaluate_router.py --json
16/16 passed, accuracy=1.0

python scripts/check_release.py
发布检查通过：已检查 130 个 Git 跟踪文件

python -m compileall -q app scripts tests
PASS
```

路由评测通过 patch 固定分类器、RAG 和 Agent 输出，不调用真实 LLM/MySQL/向量模型，见 `scripts/evaluate_router.py:1-20`、`scripts/evaluate_router.py:39-113`。因此只能写“16 条离线路由回归全通过”，不能写“模型分类准确率 100%”。

### 测试重点

21 个测试文件覆盖安全与权限、工单路由、人工工作流、售后幂等/重试、MCP、RAG 缓存/精排、SSE、知识库、文档导入、记忆、画像、视觉、SLA、基础设施和发布检查。

测试规模随 Git 演进增长：

- `3f144bb`：0 个测试文件 / 0 项测试。
- `1b7e6c5`：9 个测试文件 / 84 项测试。
- `c57a84f`：11 个测试文件 / 95 项测试。
- `2a6896a`：12 个测试文件 / 103 项测试。
- `5b1e837`：13 个测试文件 / 107 项测试。
- `9901cbb`：14 个测试文件 / 113 项测试。
- `66c90ff`：19 个测试文件 / 153 项测试。
- `ca20f79`：21 个测试文件 / 224 项测试。

仓库没有 coverage 配置或覆盖率报告，禁止写“测试覆盖率 xx%”。

## 10. README 与实现不一致项

这些差异会直接影响面试可信度，最终简历应以当前代码为准。

### 低置信度与多诉求

README 写“多诉求混杂、置信度 < 0.85 转人工”（`README.md:26-29`、`README.md:59`）；当前实现对这两类先返回澄清问题，状态仍为 `auto`，只有极端负面和高风险类别直接升级，见 `app/router.py:1434-1451`。

正确表述：**“通过情绪、置信度、多诉求和高风险类别分层路由；信息不完整先澄清，极端负面/投诉纠纷升级人工。”**

### LLM 故障处理

README 与 `config.py` 注释写“队列过载或上游不可用时自动转人工”（`README.md:44`、`README.md:311`、`app/config.py:129`）；当前路由在分类器或 Agent 失败时返回 `service_error` 可重试状态，并明确“不把普通问题误转人工”，见 `app/router.py:303-313`、`app/router.py:1095-1101`、`app/router.py:1414-1421`、`app/router.py:1458-1464`。

正确表述：**“模型异常时返回可重试的服务降级结果，避免普通咨询误建人工工单；高风险意图仍按规则转人工。”**

### 性能数字

README 写“RAG 命中毫秒级、分类 + 转人工约 1 秒”（`README.md:382-384`），但仓库没有稳定基准、请求次数、硬件、P50/P95 或真实上游条件。这只能视为描述性目标，不能写入简历量化成果。

## 11. 可直接用于简历的事实版表述

以下表述只使用已经核验的代码和测试事实。个人职责、团队人数和业务上线规模无法从仓库证明，需本人补充后再改成第一人称成果。

### 项目介绍

面向电商售前售后场景构建 AI 客服工单系统，串联 7 类工单识别、风险分层路由、RAG 知识直答、Agent 实时业务查询、人工坐席协同和售后申请闭环；基于 FastAPI、MySQL、Redis、Qdrant/Chroma 与 OpenAI 兼容模型服务实现，支持客户、客服、管理员、经理四类角色。

### 推荐亮点 1：路由与 Agent 治理

设计“确定性业务规则 -> 实时数据查询 -> RAG -> LLM 分类/Agent”的分层路由，在一次模型调用中合并类别、情绪、置信度和多诉求判断；构建 5 个受主 Agent 监管的专业 Agent、10 个场景化 Skill 和 4 个只读 MCP 工具，并通过工具白名单与服务端身份注入隔离高风险写操作和跨用户查询。

### 推荐亮点 2：人工与售后闭环

打通人工工单接单、转派、等待客户、回复、办结及 SSE 状态推送；将取消、退货、退款、维修统一建模为售后状态机，通过 SHA-256 幂等键、唯一约束、行锁、事务和递增 attempt 记录，保证重复提交复用原申请、失败重试不重复建单且保留完整错误审计。

### 推荐亮点 3：RAG 与知识治理

实现 BGE 向量召回、CrossEncoder 精排及 Qdrant -> Chroma 降级链路，引入进程内/Redis/语义多层 FAQ 缓存并让实时订单类问题绕过缓存；支持 PDF、DOCX、Markdown、TXT 内存解析、分块索引、FAQ 热更新与版本审计。

### 推荐亮点 4：工程质量

围绕权限隔离、SSE 断线恢复、RAG 缓存、Agent 审计和售后幂等构建 21 个测试文件、224 项自动化回归并全部通过；建立 16 条离线路由回归集和 23 条 RAG/守卫评测集，固定样例分别达到 16/16 通过，以及 Recall@5、Precision@1、守卫通过率 100%。

量化表述后应加限定词：路由结果是 **Mock 离线回归**；RAG 结果是 **23 条固定样例、本地 Chroma 降级环境**。若简历版面有限，可只保留“224 项回归全通过”和“16+23 条固定评测集”，把具体百分比留到面试说明。

## 12. 禁止捏造或暂不能证明的内容

当前仓库没有一手证据支持以下说法：

- “接口响应 <200ms”“P95 延迟 xx ms”。
- “日调用量 5 万/10 万”“支持 N 并发”“吞吐提升 xx%”。
- “自动处理率提升 xx%”“人工成本下降 xx%”“效率提升 xx%”。
- “线上缓存命中率 xx%”“真实节省 xx 次 LLM 调用”。
- “线上分类准确率/召回率 100%”。
- “测试覆盖率 xx%”。
- “已在生产环境稳定运行”“服务可用性 99.9%”。
- “多人团队主导/独立负责”，除非本人能够提供真实分工背景。

可以把上述方向转化为面试中的“下一步验证计划”：补充压测、接入线上指标、扩大盲测集、补 coverage、记录 P50/P95、按真实流量统计自动处理率与人工解决时长。

## 13. Git 演进证据

关键提交显示项目不是一次性堆功能，而是逐步补齐工程闭环：

- `1b7e6c5`：完善企业级 AI 客服工单系统，引入权限、安全、SSE、MCP、多 Agent、画像和 SLA，并建立首批 84 项测试。
- `51ad5b1`：增加 LLM 并发治理与容错。
- `2a6896a`：增强 SSE 断线恢复。
- `5b1e837`：增加 FAQ 版本审计。
- `9901cbb`：支持 PDF/DOCX/Markdown/TXT 多格式知识导入。
- `66c90ff`：完善退款、退货和客户服务流程，并扩展 RAG/路由评测。
- `ca20f79`：完善售后幂等、失败重试与审计闭环，测试增长至 224 项。

以上提交可通过 `git show <hash>` 继续追问到具体改动。面试准备应重点掌握三个问题：为什么高风险写操作不交给模型、如何保证重复售后不重复建单、为什么个人实时数据必须绕过 FAQ 缓存。
