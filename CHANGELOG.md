# Changelog

本项目所有重要变更记录于此，格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 新增
- 可视化工作流编排（Web 控制台 P10）：React Flow 拖拽画布、节点连线（拓扑排序）、步骤属性面板、手动运行 + 运行历史
- 工作流后台调度器：定时 / 条件 / 告警三种触发器自动执行
- 国产大模型友好别名注册表（`shuangan.llm.domestic`）：通义千问 / 文心一言 / 智谱 / 混元 / DeepSeek / Kimi / MiniMax / 百川 / 阶跃星辰，开箱即用

## [0.4.0]

### 安全加固
- 异常文本脱敏：库异常（httpx/litellm/pyodbc）的 URL、token、主机名不再泄漏到模型 / MCP / 工作流结果，统一由 `public_error_text` 在边界处脱敏
- 路径安全：CMMS REST 的资产/工单 ID 经 `path_segment` 百分号编码并拒绝 `.`/`..` 穿越
- 过滤器校验：`read_spare_parts` / `read_maintenance_history` 拒绝非法过滤器与空 `asset_id`
- 日志脱敏：httpx 请求 URL、traceback 帧局部变量不再进日志（适配等保 2.0）
- 国产通信平台（钉钉/飞书/企业微信）的 token/secret 不再进异常消息与日志

### REST 能力完善
- Generic CMMS 统一把 httpx 异常映射为 `ConnectorError` 家族；写操作明确标注「结果未知，可能已生效」
- 成功但畸形的分页响应报 `ConnectorSchemaError` 而非读成空列表
- `check_spare_parts` 与 MCP 工具返回 `{"parts","total","truncated"}`（最多 50 条并标注不完整）
- SQL 连接器：`query_timeout` 语句超时、单工作线程串行、幂等写入、错误文本脱敏
- 工作流引擎：`Step.required_inputs` 必填校验、`render_for_llm` 路径脱敏、能力→方法映射

### MCP
- 新增 `shuangan_diagnose_failure`，与 Agent 侧共用同一目录匹配与排名
- `allowed_hosts` / `allowed_origins` DNS-rebinding 防护

## [0.3.1]

### 新增
- 设备/实体解析：`Asset.aliases` 别名字段；整词 ID 匹配；解析裁决（高/中/低置信度）；可回答的消歧（支持中文序数「第二个」）
- Agent 运行时：人机回环写确认（默认开启）；写目标授权门；基于索引的 `[n]` RAG 引用；输出权威门
- 故障模式：`READ_FAILURE_MODES` 声明式能力；Excel/SQL/GenericCMMS 三处故障模式源
- 文档 RAG：章节感知分块、父文档检索、可切换 embedder、Docling 布局解析、BM25+RRF 混合检索、交叉编码器重排
- 工单 ID：确定性内容哈希 `WO-AUTO-<sha8>`

## [0.3.0]

### 修复
- 趋势预测公式：从最新读数外推而非回归原点
- 标准偏差计算：样本标准偏差（Bessel 校正）
- 决策引擎：同时处理上升/下降双向趋势
- 中文实体解析：词典式中文工业术语分词
- 中文通信平台（微信/钉钉/飞书）：`listen()` 启动真实 Webhook 服务器
- 工单 ID 碰撞：增加 UUID4 后缀

## [0.2.1]

- 连接器生态完善、MCP Server 层、Excel/CSV 与 SQL 基板

## [0.2.0]

- 工作流引擎、IoT 连接器（OPC-UA / MQTT）、Slack / Email / 日历、沙盒模式

## [0.1.1]

- 稳定修复

## [0.1.0]

- 核心领域模型、CMMS 连接器、DocumentStore RAG、Telegram、Agent 运行时
