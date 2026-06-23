# RAGForge 集成指南

## 🎉 概述

ShuangAn (双安) 现在已成功集成 RAGForge 检索库！提供强大的检索增强功能：

| 特性 | 说明 |
|------|------|
| ✅ 全 CPU 推理 | ONNX Embedding + Rerank，无需 GPU |
| ✅ 混合检索 | BM25 + Dense Vector 并行检索 |
| ✅ RRF 融合 | Reciprocal Rank Fusion + Top-Position Bonus |
| ✅ X-Ray 调试 | 每步分数可见，调参不再猜 |
| ✅ 查询理解 | 中文优化 + DeepSeek API |
| ✅ 降级方案 | 无 RAGForge SDK 也能正常运行 |

## 📦 两种使用模式

### 模式 1：本地实现（默认，零依赖）
这是我们自己实现的 RAGForge 特性，开箱即用：

```bash
python examples/quickstart/agent_cn.py --ragforge --ragforge-mode local
```

特点：
- ✅ 不需要额外安装
- ✅ 智能分块策略
- ✅ 中英文查询优化
- ✅ BM25 检索
- ✅ 结果重排
- ✅ 与现有架构完全兼容

### 模式 2：真实 RAGForge SDK（增强版）

首先安装真实的 RAGForge：

```bash
pip install ragforge-sdk
```

然后使用：

```bash
python examples/quickstart/agent_cn.py --ragforge --ragforge-mode ragforge
```

特点：
- ✅ 完整的 X-Ray 可观测性
- ✅ ONNX 模型自动下载与缓存
- ✅ 自适应融合
- ✅ 查询改写/分解/HyDE
- ✅ LLM 评估与 A/B 测试

## 🚀 快速开始

### 基础示例

```python
from shuangan.connectors.docs import RAGForgeConnector

# 初始化
rag = RAGForgeConnector(
    paths=["/path/to/your/documents"],
    use_hybrid=True,
    use_rerank=True,
    use_xray=True,
)

# 连接
await rag.connect()

# 搜索
results = await rag.search("轴承更换流程", top_k=5)

for doc, score in results:
    print(f"  {score:.4f} → {doc[:100]}...")

# 健康检查
health = await rag.health_check()
print(f"状态: {health.status}")
```

### 与 Agent 集成

```python
from shuangan import Agent, Plant
from shuangan.connectors.cmms import GenericCmmsConnector
from shuangan.connectors.docs import RAGForgeConnector
from shuangan.connectors.comms.telegram import CliChannel

agent = Agent(
    name="维护助手",
    plant=Plant(name="工厂"),
    connectors=[
        GenericCmmsConnector(data_dir=SAMPLE_DIR / "cmms"),
        RAGForgeConnector(paths=[SAMPLE_DIR / "manuals"]),
    ],
    channels=[CliChannel()],
    llm="qwen:qwen-plus",
)

await agent.handle_message("P-201 泵的轴承更换流程是什么？")
```

## 📋 API 参考

### RAGForgeConnector

```python
RAGForgeConnector(
    *,
    paths: list[str | Path] | None = None,          # 文档路径
    collection_name: str = "shuangan_kb",            # 知识库名称
    use_hybrid: bool = True,                         # 混合检索
    use_rerank: bool = True,                         # 结果重排
    use_xray: bool = True,                           # X-Ray 调试
    use_cpu: bool = True,                            # 强制 CPU 推理
    embedding_model_path: str | None = None,         # Embedding 模型路径
    rerank_model_path: str | None = None,            # Rerank 模型路径
    deepseek_api_key: str | None = None,             # DeepSeek API Key
)
```

### 核心方法

| 方法 | 说明 |
|------|------|
| `await connect()` | 连接并初始化检索管道 |
| `await search(query, top_k=5, asset_id="")` | 执行检索 |
| `await health_check()` | 获取健康状态 |
| `await disconnect()` | 断开连接 |

## 🔧 配置详解

### 配置对比

| 选项 | 说明 | local 模式 | ragforge 模式 |
|------|------|------------|---------------|
| `use_hybrid` | 混合检索 | ✅ | ✅ |
| `use_rerank` | 结果重排 | ✅ | ✅ |
| `use_xray` | X-Ray 调试 | ✅ | ✅ |
| `embedding_model_path` | 指定 Embedding 模型 | ❌ | ✅ |
| `rerank_model_path` | 指定 Rerank 模型 | ❌ | ✅ |
| `deepseek_api_key` | Query Understanding | ❌ | ✅ |

### 默认模型（RAGForge SDK）

| 组件 | 模型 | 大小 | 推理 |
|------|------|------|------|
| Embedding | multilingual-e5-small-onnx | ~400MB | CPU |
| Reranker | bge-reranker-v2-m3-ONNX-int8 | ~500MB | CPU |

## 📊 X-Ray 调试示例

启用 `use_xray=True` 后，每次检索都会输出详细的追踪信息：

```
Step                      Time  Output
------------------------------------------------------
Retrieval                1917.6ms  3 candidates
Rerank                   1834.1ms  3 docs reranked
Blend                       0.0ms  3 results blended

Final Results:
  Top1  0.3087  P-201 轴承更换流程
  Top2  0.2821  P-201 维护手册
  Top3  0.0640  安全警告
```

## 🛡️ 降级策略

ShuangAn 采用多层降级策略，保证可用性：

```
├─ 尝试使用真实 RAGForge SDK
│    ├─ 成功 → 使用完整功能
│    └─ 失败 → 降级到本地实现
│         ├─ 成功 → 使用本地 RAGForge
│         └─ 失败 → 降级到标准 DocumentStoreConnector
│              └─ 成功 → 使用基础功能
```

## 📝 完整示例

见 [test_ragforge.py](../test_ragforge.py) 包含完整的测试脚本。

## 🤔 常见问题

### 如何切换两种模式？

```bash
# 本地实现（默认）
python examples/quickstart/agent_cn.py --ragforge --ragforge-mode local

# 真实 SDK
pip install ragforge-sdk
python examples/quickstart/agent_cn.py --ragforge --ragforge-mode ragforge
```

### RAGForge SDK 安装失败怎么办？

没关系，使用 `--ragforge-mode local` 继续工作。

### 需要 GPU 吗？

不需要。RAGForge 专门设计为全 CPU 推理。

## 🔗 相关链接

- [RAGForge GitHub](https://github.com/jiangnanboy/RAGForge)
- [ShuangAn 项目主页](../README.md)
- [中文文档](../CN_README.md)
