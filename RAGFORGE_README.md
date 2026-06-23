# RAGForge — 增强版 RAG 引擎

RAGForge 是 ShuangAn (双安) 中的增强版 RAG (检索增强生成) 引擎，针对工业维护场景优化。

## 功能特性

### 1. 智能分块策略 (Smart Chunking)
- **按标题分块**: 识别文档标题结构，保持章节完整性
- **按步骤分块**: 对维护手册中的操作步骤保持完整
- **混合分块**: 自动选择最优分块策略

### 2. 查询重写 (Query Rewriting)
- **中文查询优化**: 识别中文搜索词，扩展关键词
- **术语翻译**: 中英文工业术语自动映射
- **同义词扩展**: 提高召回率

### 3. 混合搜索 (Hybrid Search)
- **关键词搜索**: BM25-like 评分算法
- **向量搜索**: (可扩展) 语义相似度
- **结果融合**: 去重并重排序

### 4. 结果重排 (Reranking)
- **匹配密度得分**: 查询词出现频率
- **位置权重**: 靠前的内容更重要
- **结构特征**: 包含步骤、编号的内容优先
- **相关性分级**: high/medium/low 三级标注

### 5. 上下文压缩 (Context Compression)
- **去重**: 移除重复内容
- **元数据增强**: 记录块类型、是否包含步骤等

## 快速开始

### 基本用法

```python
from shuangan.connectors.docs import RAGForgeConnector

# 初始化
rag = RAGForgeConnector(
    paths=["/path/to/manuals"],
    use_hybrid_search=True,
    use_reranking=True,
    use_query_rewriting=True,
    language="zh",
)

# 连接并索引
await rag.connect()

# 搜索
results = await rag.search("泵 P-201 轴承更换步骤", top_k=5)

# 查看结果
for r in results:
    print(f"[{r.relevance_level}] {r.source}")
    print(f"  内容: {r.content}")
```

### 在 Agent 中使用

```python
# 使用 --ragforge 选项
python examples/quickstart/agent_cn.py --llm qwen:qwen-plus --ragforge
```

## 中英文术语映射

内置支持常用工业术语的中英文翻译：

| 中文 | 英文 |
|------|------|
| 泵 | pump |
| 轴承 | bearing |
| 压缩机 | compressor |
| 维护 | maintenance, service |
| 更换 | replace, replacement |
| 安全/警告 | safety, warning |
| P-201 | pump P-201 |
| COMP-301 | compressor COMP-301 |

## 性能优化建议

### 1. 文档准备
- 使用标准的 Markdown 标题结构 (`#`, `##`)
- 编号步骤使用标准格式 (`1.`, `步骤 1.`)
- 避免过长段落

### 2. 索引配置
```python
# 中等规模文档库
rag = RAGForgeConnector(
    paths=[...],
    chunk_size=1000,   # 适合维护手册
    chunk_overlap=200, # 保持上下文连贯
)
```

## RAGForge vs 标准版

| 特性 | 标准版 | RAGForge |
|------|--------|---------|
| 分块方式 | 固定长度 | 智能策略 |
| 查询处理 | 原样搜索 | 重写/扩展 |
| 搜索方式 | 关键词 | 混合搜索 |
| 结果排序 | 基础分数 | 多因素重排 |
| 中文支持 | 基础 | 优化支持 |

## 扩展功能 (TODO)

- 向量存储集成 (ChromaDB / Milvus)
- 交叉编码器重排
- 缓存层
- 增量索引更新
- 批量索引优化

## 故障排除

### 搜索结果为空
- 检查文档路径是否正确
- 尝试使用更简单的关键词
- 确认文档格式支持 (Markdown, PDF, DOCX)

### 结果不够相关
- 调整 `top_k` 参数
- 尝试不同的分块配置
- 启用 `use_reranking=True`

## 测试

运行内置测试：

```bash
python test_ragforge.py
```

## 许可证

与 ShuangAn 相同。

