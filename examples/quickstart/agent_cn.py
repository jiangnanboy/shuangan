#!/usr/bin/env python3
"""ShuangAn - 国内环境版快速入门。

支持国内主流大模型提供商：
- 通义千问 (qwen)
- 文心一言 (wenxin)
- 智谱AI (zhipu)
- 腾讯混元 (hunyuan)
- 本地 Ollama 模型

快速开始：
pip install shuangan-ai[litellm,docs-rag]
ollama pull llama3  # 或者配置你的 API key
python agent_cn.py
"""

from __future__ import annotations

import sys
from pathlib import Path

_repo_root = Path(__file__).resolve().parent.parent.parent
_examples_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_repo_root / "src"))
sys.path.insert(0, str(_examples_dir))

from _mode import add_mode_flags, resolve_sandbox  # noqa: E402
from _preflight import check  # noqa: E402

from shuangan import Agent, Plant
from shuangan.connectors.cmms import GenericCmmsConnector
from shuangan.connectors.comms.telegram import CliChannel
from shuangan.connectors.docs import (
    DocumentStoreConnector, 
    RAGForgeConnector, 
    LocalRAGForgeConnector,
    QdrantRAGForgeConnector,
)

SAMPLE_DIR = _examples_dir / "sample_data"


def _build_agent(llm: str = "ollama:llama3", sandbox: bool = False, use_ragforge: bool = False, ragforge_mode: str = "local", use_qdrant: bool = False) -> Agent:
    """构建代理，支持国内 LLM 提供商。

    可选的 LLM 配置:
    - ollama:llama3 (本地免费)
    - openai:gpt-4o (国际版)
    - qwen:qwen-plus (阿里云通义千问)
    - wenxin:ernie-4.0 (百度文心一言)
    - zhipu:glm-4 (智谱 AI)
    - hunyuan:hunyuan-pro (腾讯混元)
    - deepseek:deepseek-chat (DeepSeek)
    
    可选的 RAGForge 模式:
    - "local": 本地实现 (默认，无需安装)
    - "ragforge": 使用 pip install ragforge-sdk 提供的增强版
    """
    doc_connector = None
    
    if use_qdrant:
        # 使用 Qdrant + RAGForge 融合（推荐）
        doc_connector = QdrantRAGForgeConnector(
            paths=[SAMPLE_DIR / "manuals"],
            use_hybrid_search=True,
            use_reranking=True,
            use_query_rewriting=True,
            language="zh",
            qdrant_location=".qdrant_data",  # 本地持久化到文件夹
        )
    elif use_ragforge and ragforge_mode == "ragforge":
        # 使用真实的 RAGForge SDK（全 CPU 推理）
        doc_connector = RAGForgeConnector(
            paths=[SAMPLE_DIR / "manuals"],
            use_hybrid=True,
            use_rerank=True,
            use_xray=True,
        )
    elif use_ragforge:
        # 使用 RAGForge 本地实现（我们自己写的）
        doc_connector = LocalRAGForgeConnector(
            paths=[SAMPLE_DIR / "manuals"],
            use_hybrid_search=True,
            use_reranking=True,
            use_query_rewriting=True,
            language="zh",
        )
    else:
        # 使用普通版本 RAG
        doc_connector = DocumentStoreConnector(paths=[SAMPLE_DIR / "manuals"])
    
    return Agent(
        name="Maintenance Assistant",
        plant=Plant(name="Demo Plant"),
        connectors=[
            GenericCmmsConnector(data_dir=SAMPLE_DIR / "cmms"),
            doc_connector,
        ],
        channels=[CliChannel()],
        llm=llm,
        sandbox=sandbox,
    )


def main() -> None:
    import argparse

    from shuangan.observability.logging import configure_logging

    parser = argparse.ArgumentParser(description="ShuangAn Quickstart - 国内环境版")
    parser.add_argument(
        "--llm",
        default="ollama:llama3",
        help="LLM provider:model (国内支持 qwen, wenxin, zhipu, hunyuan)",
    )
    parser.add_argument(
        "--ragforge",
        action="store_true",
        help="使用 RAGForge 增强版 RAG（智能分块、重排）",
    )
    parser.add_argument(
        "--ragforge-mode",
        default="local",
        choices=["local", "ragforge"],
        help="RAGForge 模式：local (默认) 或 ragforge (需 pip install ragforge-sdk)",
    )
    parser.add_argument(
        "--qdrant",
        action="store_true",
        help="使用 Qdrant + RAGForge 融合（推荐，支持向量+BM25混合搜索和持久化）",
    )

    add_mode_flags(parser, default_sandbox=False)
    parser.add_argument("--verbose", action="store_true", help="Debug logging")
    args = parser.parse_args()

    configure_logging(level="DEBUG" if args.verbose else "INFO")
    check(llm=args.llm, sample_dir=SAMPLE_DIR)

    # Quickstart is read-mostly Q&A: default to LIVE so users can experiment freely.
    sandbox = resolve_sandbox(args, default=False)

    # Build agent with CLI overrides
    agent = _build_agent(
        llm=args.llm, 
        sandbox=sandbox, 
        use_ragforge=args.ragforge,
        ragforge_mode=args.ragforge_mode,
        use_qdrant=args.qdrant,
    )

    mode = "SANDBOX" if sandbox else "LIVE"
    if args.qdrant:
        rag_mode = "Qdrant + RAGForge 融合版（推荐，支持向量+BM25混合搜索和持久化）"
    elif args.ragforge:
        rag_mode = f"RAGForge 增强版 ({args.ragforge_mode})"
    else:
        rag_mode = "标准版"
    print(f"\n{'=' * 60}")
    print(f"  ShuangAn Quickstart (国内环境) | LLM: {args.llm} | Mode: {mode}")
    print(f"  RAG: {rag_mode}")
    print(f"{'=' * 60}")
    print()
    print("  可用的国内 LLM 选项:")
    print("    --llm ollama:llama3          (本地运行，免费)")
    print("    --llm qwen:qwen-plus         (阿里云通义千问，需 DASHSCOPE_API_KEY)")
    print("    --llm wenxin:ernie-4.0       (百度文心一言，需 QIANFAN_*)")
    print("    --llm zhipu:glm-4            (智谱 AI，需 ZHIPUAI_API_KEY)")
    print("    --llm hunyuan:hunyuan-pro    (腾讯混元，需 TENCENTCLOUD_*)")
    print("    --llm deepseek:deepseek-chat (DeepSeek，需 DEEPSEEK_API_KEY)")
    print()
    print("  RAG 选项:")
    print("    --qdrant                     启用 Qdrant + RAGForge 融合版（推荐，支持向量+BM25混合搜索和持久化）")
    print("    --ragforge                   启用 RAGForge 增强版")
    print("    --ragforge-mode MODE         RAGForge 模式：local (默认) 或 ragforge (需 pip install ragforge-sdk)")
    print()
    print("  RAGForge 对比:")
    print("    local   = 我们自己实现的 RAGForge 特性，零依赖")
    print("    ragforge = 使用真实的 pip install ragforge-sdk，全 CPU 推理")
    print()
    print("  示例问题:")
    print('    "P-201 泵的轴承更换流程是什么？"')
    print('    "有多少个备用轴承在库存中？"')
    print('    "列出所有关键设备"')
    print('    "创建一个优先级为高的轴承更换工单"')
    print()
    print("  输入 'quit' 或按 Ctrl+C 退出。")
    print(f"{'=' * 60}\n")

    agent.run()


if __name__ == "__main__":
    main()
