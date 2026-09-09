"""Document and knowledge connector implementations."""

from shuangan.connectors.docs.chunking import (
    MatchChunk,
    ParentSection,
    SectionAwareSplitter,
)
from shuangan.connectors.docs.document_store import DocumentChunk, DocumentStoreConnector
from shuangan.connectors.docs.excel import ExcelCsvConnector
from shuangan.connectors.docs.metadata import DocumentMetadata
from shuangan.connectors.docs.parsing import (
    LayoutAwareParser,
    ParsedDocument,
    Section,
    TableBlock,
)
from shuangan.connectors.docs.rag_forge import RAGForgeConnector as LocalRAGForgeConnector
from shuangan.connectors.docs.ragforge import RAGForgeConnector
from shuangan.connectors.docs.qdrant_ragforge import QdrantRAGForgeConnector

# 兼容性别名
RAGForge = RAGForgeConnector
QdrantRAGForge = QdrantRAGForgeConnector

__all__ = [
    "DocumentChunk",
    "DocumentMetadata",
    "DocumentStoreConnector",
    "ExcelCsvConnector",
    "LayoutAwareParser",
    "MatchChunk",
    "ParentSection",
    "ParsedDocument",
    "Section",
    "SectionAwareSplitter",
    "TableBlock",
    "RAGForgeConnector",
    "RAGForge",
    "LocalRAGForgeConnector",
    "QdrantRAGForgeConnector",
    "QdrantRAGForge",
]

