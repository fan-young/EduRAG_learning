"""EduRAG 文档检索与生成组件。

组件采用延迟导入，避免仅使用文档或提示词工具时就加载大型模型。
"""

__all__ = ["RAGPrompts", "VectorStore", "RAGSystem"]


def __getattr__(name):
    if name == "RAGPrompts":
        from .core.prompts import RAGPrompts

        return RAGPrompts
    if name == "VectorStore":
        from .core.vector_store import VectorStore

        return VectorStore
    if name == "RAGSystem":
        from .core.new_rag_system import RAGSystem

        return RAGSystem
    raise AttributeError(name)
