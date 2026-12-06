"""融合 FAQ、RAG、对话历史和流式输出的 EduRAG 主服务。"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterable

import pymysql
from openai import OpenAI

from base.config import config
from base.logger import logger
from mysql_qa import BM25Search, MySQLClient, RedisClient


class IntegratedQASystem:
    """先查询 FAQ，未可靠命中时回退到文档 RAG。"""

    def __init__(
        self,
        mysql_client=None,
        redis_client=None,
        bm25_search=None,
        vector_store=None,
        rag_system=None,
        llm_client=None,
        config_obj=config,
    ):
        self.logger = logger
        self.config = config_obj
        self.mysql_client = mysql_client or MySQLClient()
        self.redis_client = redis_client or RedisClient()
        self.bm25_search = bm25_search or BM25Search(
            self.redis_client, self.mysql_client
        )

        self.client = llm_client
        self.vector_store = vector_store
        self.rag_system = rag_system
        if self.rag_system is None:
            from rag_qa import RAGSystem, VectorStore

            self.client = self.client or OpenAI(
                api_key=self.config.require_llm_api_key(),
                base_url=self.config.DASHSCOPE_BASE_URL,
            )
            self.vector_store = self.vector_store or VectorStore()
            self.rag_system = RAGSystem(self.vector_store, self.call_dashscope)

        self.init_conversation_table()

    def init_conversation_table(self):
        """创建用于保存最近对话的表。"""
        try:
            self.mysql_client.cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    session_id VARCHAR(36) NOT NULL,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    timestamp DATETIME NOT NULL,
                    INDEX idx_session_id (session_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
            self.mysql_client.connection.commit()
            self.logger.info("对话历史表初始化成功")
        except pymysql.MySQLError:
            self.logger.exception("初始化对话历史表失败")
            raise

    def call_dashscope(self, prompt):
        """以生成器形式返回 DashScope 的流式文本。"""
        if self.client is None:
            raise RuntimeError("LLM 客户端尚未初始化")
        try:
            completion = self.client.chat.completions.create(
                model=self.config.LLM_MODEL,
                messages=[
                    {"role": "system", "content": "你是一个有用的学习助手。"},
                    {"role": "user", "content": prompt},
                ],
                timeout=30,
                stream=True,
            )
            for chunk in completion:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as exc:
            self.logger.exception("LLM 调用失败")
            yield f"错误：LLM 调用失败 - {exc}"

    def _fetch_recent_history(self, session_id):
        if not session_id:
            return []
        try:
            self.mysql_client.cursor.execute(
                """
                SELECT question, answer
                FROM conversations
                WHERE session_id = %s
                ORDER BY timestamp DESC, id DESC
                LIMIT %s
                """,
                (session_id, 5),
            )
            rows = self.mysql_client.cursor.fetchall()
            return [
                {"question": question, "answer": answer}
                for question, answer in reversed(rows)
            ]
        except pymysql.MySQLError:
            self.logger.exception("获取对话历史失败")
            return []

    def get_session_history(self, session_id):
        return self._fetch_recent_history(session_id)

    def update_session_history(self, session_id, question, answer):
        if not session_id:
            return []
        try:
            self.mysql_client.cursor.execute(
                """
                INSERT INTO conversations (session_id, question, answer, timestamp)
                VALUES (%s, %s, %s, NOW())
                """,
                (session_id, question, answer),
            )
            self.mysql_client.cursor.execute(
                """
                DELETE FROM conversations
                WHERE session_id = %s
                  AND id NOT IN (
                    SELECT id FROM (
                      SELECT id FROM conversations
                      WHERE session_id = %s
                      ORDER BY timestamp DESC, id DESC
                      LIMIT 5
                    ) AS recent_rows
                  )
                """,
                (session_id, session_id),
            )
            self.mysql_client.connection.commit()
            return self._fetch_recent_history(session_id)
        except Exception:
            self.mysql_client.connection.rollback()
            self.logger.exception("更新对话历史失败")
            raise

    def clear_session_history(self, session_id):
        try:
            self.mysql_client.cursor.execute(
                "DELETE FROM conversations WHERE session_id = %s", (session_id,)
            )
            self.mysql_client.connection.commit()
            return True
        except pymysql.MySQLError:
            self.mysql_client.connection.rollback()
            self.logger.exception("清除对话历史失败")
            return False

    @staticmethod
    def _as_tokens(result) -> Iterable[str]:
        if result is None:
            return ()
        if isinstance(result, str):
            return (result,)
        return result

    def query(self, query, source_filter=None, session_id=None):
        """逐段返回 ``(文本, 是否结束)``。"""
        query = (query or "").strip()
        if not query:
            yield "请输入问题", True
            return
        if source_filter and source_filter not in self.config.VALID_SOURCES:
            raise ValueError(f"不支持的学科类别: {source_filter}")

        start_time = time.time()
        history = self.get_session_history(session_id)
        answer, need_rag = self.bm25_search.search(query, threshold=0.85)

        if answer:
            if session_id:
                self.update_session_history(session_id, query, answer)
            self.logger.info("FAQ 查询完成，耗时 %.2f 秒", time.time() - start_time)
            yield answer, True
            return

        if not need_rag:
            yield "未找到答案", True
            return

        self.logger.info("FAQ 未可靠命中，回退到 RAG")
        collected = []
        rag_result = self.rag_system.generate_answer(
            query, source_filter=source_filter, history=history
        )
        for token in self._as_tokens(rag_result):
            if token:
                text = str(token)
                collected.append(text)
                yield text, False

        answer = "".join(collected)
        if session_id and answer:
            self.update_session_history(session_id, query, answer)
        self.logger.info("RAG 查询完成，耗时 %.2f 秒", time.time() - start_time)
        yield "", True

    def close(self):
        if self.mysql_client:
            self.mysql_client.close()


def main():
    qa_system = IntegratedQASystem()
    session_id = str(uuid.uuid4())
    print("\n欢迎使用集成问答系统！输入 exit 退出。")
    print(f"会话 ID: {session_id}")
    try:
        while True:
            query = input("\n输入查询: ").strip()
            if query.lower() == "exit":
                break
            source_filter = input(
                f"学科类别 ({'/'.join(qa_system.config.VALID_SOURCES)}，回车不过滤): "
            ).strip() or None
            print("答案: ", end="", flush=True)
            for token, is_complete in qa_system.query(
                query, source_filter=source_filter, session_id=session_id
            ):
                if token:
                    print(token, end="", flush=True)
                if is_complete:
                    print()
                    break
    finally:
        qa_system.close()


if __name__ == "__main__":
    main()
