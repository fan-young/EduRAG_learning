"""RAG、融合查询和 Web API 的离线测试。"""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.documents import Document

from app import create_app
from new_main import IntegratedQASystem
from rag_qa.core.document_processor import process_documents
from rag_qa.core.new_rag_system import RAGSystem
from rag_qa.core.vector_store import VectorStore


class FakeSparseRow:
    def __init__(self, index):
        self.indices = [index]
        self.data = [0.75]


class FakeSparseRows:
    def __getitem__(self, key):
        index = key[0] if isinstance(key, list) else 0
        return FakeSparseRow(index + 1)


class FakeEmbedding:
    dim = {"dense": 2}

    def __call__(self, texts):
        return {
            "dense": [[1.0, float(i)] for i, _ in enumerate(texts)],
            "sparse": FakeSparseRows(),
        }


class FakeReranker:
    def predict(self, pairs):
        return [0.1, 0.9][: len(pairs)]


class FakeSchema:
    def __init__(self):
        self.fields = []

    def add_field(self, **kwargs):
        self.fields.append(kwargs)


class FakeIndexParams:
    def __init__(self):
        self.indexes = []

    def add_index(self, **kwargs):
        self.indexes.append(kwargs)


class FakeMilvusClient:
    def __init__(self):
        self.schema = None
        self.indexes = None
        self.upserted = []
        self.flushed = False
        self.loaded = False
        self.search_kwargs = None

    def has_collection(self, _name):
        return False

    def create_schema(self, **_kwargs):
        self.schema = FakeSchema()
        return self.schema

    def prepare_index_params(self):
        self.indexes = FakeIndexParams()
        return self.indexes

    def create_collection(self, **_kwargs):
        return None

    def load_collection(self, _name):
        self.loaded = True

    def upsert(self, collection_name, data):
        self.upserted.extend(data)

    def flush(self, collection_name):
        self.flushed = True

    def hybrid_search(self, **kwargs):
        self.search_kwargs = kwargs
        return [[
            {
                "entity": {
                    "text": "子块一",
                    "parent_id": "p1",
                    "parent_content": "父块一",
                    "source": "ai",
                    "timestamp": "t1",
                }
            },
            {
                "entity": {
                    "text": "子块二",
                    "parent_id": "p2",
                    "parent_content": "父块二",
                    "source": "ai",
                    "timestamp": "t2",
                }
            },
        ]]


class DocumentAndVectorStoreTest(TestCase):
    def test_parent_child_document_splitting(self):
        source = Document(
            page_content="第一段介绍人工智能。第二段介绍机器学习。第三段介绍深度学习。",
            metadata={"file_path": "/tmp/ai_data/demo.txt", "source": "ai"},
        )
        with patch(
            "rag_qa.core.document_processor.load_documents_from_directory",
            return_value=[source],
        ):
            chunks = process_documents(
                "/tmp/ai_data", parent_chunk_size=20, child_chunk_size=10, chunk_overlap=2
            )

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all("parent_id" in chunk.metadata for chunk in chunks))
        self.assertTrue(all("parent_content" in chunk.metadata for chunk in chunks))

    def test_vector_insert_hybrid_search_and_rerank(self):
        client = FakeMilvusClient()
        store = VectorStore(
            collection_name="test_collection",
            client=client,
            embedding_function=FakeEmbedding(),
            reranker=FakeReranker(),
        )
        documents = [
            Document(
                page_content="人工智能课程内容",
                metadata={
                    "parent_id": "p1",
                    "parent_content": "父块一",
                    "source": "ai",
                    "timestamp": "t1",
                },
            )
        ]

        self.assertEqual(store.add_documents(documents), 1)
        self.assertEqual(client.upserted[0]["sparse_vector"], {1: 0.75})
        self.assertTrue(client.flushed)

        results = store.hybrid_search_with_rerank(
            "课程是什么", k=3, source_filter="ai"
        )
        self.assertEqual([doc.page_content for doc in results], ["父块二", "父块一"])
        self.assertTrue(client.loaded)


class FakeClassifier:
    def __init__(self, category):
        self.category = category

    def predict_category(self, _query):
        return self.category


class FakeStrategy:
    def __init__(self, strategy="直接检索"):
        self.strategy = strategy

    def select_strategy(self, _query):
        return self.strategy


class FakeVectorStore:
    def __init__(self):
        self.calls = []

    def hybrid_search_with_rerank(self, query, k, source_filter=None):
        self.calls.append((query, k, source_filter))
        return [Document(page_content="检索到的课程资料", metadata={})]


def streaming_llm(prompt):
    if "假设答案" in prompt:
        yield "人工智能课程假设答案"
    else:
        yield "根据资料"
        yield "生成回答"


class RAGSystemTest(TestCase):
    def test_professional_query_retrieves_context_and_streams(self):
        vector_store = FakeVectorStore()
        rag = RAGSystem(
            vector_store,
            streaming_llm,
            query_classifier=FakeClassifier("专业咨询"),
            strategy_selector=FakeStrategy("直接检索"),
        )

        answer = "".join(rag.generate_answer("课程是什么", source_filter="ai"))

        self.assertEqual(answer, "根据资料生成回答")
        self.assertEqual(vector_store.calls[0][2], "ai")

    def test_hyde_consumes_stream_for_intermediate_query(self):
        vector_store = FakeVectorStore()
        rag = RAGSystem(
            vector_store,
            streaming_llm,
            query_classifier=FakeClassifier("专业咨询"),
            strategy_selector=FakeStrategy("假设问题检索"),
        )

        list(rag.generate_answer("抽象问题", source_filter="ai"))

        self.assertEqual(vector_store.calls[0][0], "人工智能课程假设答案")
        self.assertEqual(vector_store.calls[0][2], "ai")


class FakeConnection:
    def commit(self):
        pass

    def rollback(self):
        pass


class FakeCursor:
    def __init__(self):
        self.rows = []
        self.commands = []

    def execute(self, sql, _params=None):
        self.commands.append((sql, _params))
        if "SELECT question, answer" in sql:
            self.rows = []

    def fetchall(self):
        return self.rows


class FakeMysql:
    def __init__(self):
        self.cursor = FakeCursor()
        self.connection = FakeConnection()
        self.closed = False

    def close(self):
        self.closed = True


class FakeBM25:
    def __init__(self, result):
        self.result = result

    def search(self, _query, threshold=0.85):
        return self.result


class FakeRAG:
    def generate_answer(self, _query, source_filter=None, history=None):
        return iter(("RAG", "答案"))


class IntegratedAndApiTest(TestCase):
    def build_system(self, faq_result):
        return IntegratedQASystem(
            mysql_client=FakeMysql(),
            redis_client=object(),
            bm25_search=FakeBM25(faq_result),
            rag_system=FakeRAG(),
            config_obj=SimpleNamespace(VALID_SOURCES=["ai", "java"]),
        )

    def test_integrated_system_uses_faq_then_falls_back_to_rag(self):
        faq_system = self.build_system(("FAQ答案", False))
        self.assertEqual(list(faq_system.query("问题")), [("FAQ答案", True)])

        rag_system = self.build_system((None, True))
        self.assertEqual(
            list(rag_system.query("新问题", source_filter="ai")),
            [("RAG", False), ("答案", False), ("", True)],
        )

    def test_fastapi_health_greeting_and_sources(self):
        qa = self.build_system((None, True))
        with TestClient(create_app(qa)) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/api/sources").json(), {"sources": ["ai", "java"]})
            response = client.post("/api/query", json={"query": "你好"})
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json()["is_streaming"])

        faq_qa = self.build_system(("FAQ答案", False))
        with TestClient(create_app(faq_qa)) as client:
            response = client.post(
                "/api/query",
                json={"query": "课程问题", "session_id": "session-1"},
            )
            self.assertEqual(response.json()["answer"], "FAQ答案")
            self.assertTrue(
                any(
                    "INSERT INTO conversations" in sql
                    for sql, _ in faq_qa.mysql_client.cursor.commands
                )
            )


if __name__ == "__main__":
    import unittest

    unittest.main()
