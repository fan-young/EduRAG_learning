"""基于 MySQL、Redis 和 BM25 的 FAQ 问答组件。

组件采用延迟导入，初始化数据库时不会额外加载 jieba、Redis 和 BM25。
"""

__all__ = ["MysqlClient", "MySQLClient", "RedisClient", "BM25Search"]


def __getattr__(name):
    if name in {"MysqlClient", "MySQLClient"}:
        from .db.mysql_client import MySQLClient, MysqlClient

        return {"MysqlClient": MysqlClient, "MySQLClient": MySQLClient}[name]
    if name == "RedisClient":
        from .cache.redis_client import RedisClient

        return RedisClient
    if name == "BM25Search":
        from .retrieval.bm25_search import BM25Search

        return BM25Search
    raise AttributeError(name)
