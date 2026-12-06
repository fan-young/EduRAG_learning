"""项目配置管理。

配置优先级为：环境变量 > ``config.ini`` > 代码中的安全默认值。
本地密钥应写入 ``.env`` 或环境变量，不应提交到 Git。
"""

from __future__ import annotations

import configparser
import json
import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_FILE = PROJECT_ROOT / "config.ini"

# 将第三方模型缓存放在项目自己的忽略目录，避免依赖用户主目录权限。
os.environ.setdefault("HF_HOME", str(PROJECT_ROOT / ".cache" / "huggingface"))
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


def _load_dotenv() -> None:
    """在安装了 python-dotenv 时自动加载项目根目录的 .env。"""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(PROJECT_ROOT / ".env", override=False)


_load_dotenv()


class Config:
    """读取 EduRAG 各组件使用的统一配置。"""

    def __init__(self, config_file: str | os.PathLike | None = None):
        self.PROJECT_ROOT = str(PROJECT_ROOT)
        self.LOG_DIR = str(PROJECT_ROOT / "logs")
        self.DATA_DIR = str(PROJECT_ROOT / "rag_qa" / "data")
        self.MODELS_DIR = str(PROJECT_ROOT / "rag_qa" / "models")
        self.EDU_DOCUMENT_LOADERS_DIR = str(
            PROJECT_ROOT / "rag_qa" / "edu_document_loaders"
        )

        self.config_file = Path(config_file) if config_file else DEFAULT_CONFIG_FILE
        self.config = configparser.ConfigParser(
            interpolation=configparser.ExtendedInterpolation()
        )
        # config.ini 是本机配置且被 Git 忽略。文件不存在时仍可使用
        # 环境变量和下方默认值，便于刚克隆项目时先查看帮助或运行测试。
        self.config.read(self.config_file, encoding="utf-8")

        self.MYSQL_HOST = self._get("mysql", "host", "MYSQL_HOST", "localhost")
        self.MYSQL_PORT = self._getint("mysql", "port", "MYSQL_PORT", 3306)
        self.MYSQL_USER = self._get("mysql", "user", "MYSQL_USER", "edu_rag")
        self.MYSQL_PASSWORD = self._get("mysql", "password", "MYSQL_PASSWORD", "")
        self.MYSQL_DATABASE = self._get(
            "mysql", "database", "MYSQL_DATABASE", "subjects_kg"
        )

        self.REDIS_HOST = self._get("redis", "host", "REDIS_HOST", "localhost")
        self.REDIS_PORT = self._getint("redis", "port", "REDIS_PORT", 6379)
        self.REDIS_PASSWORD = (
            self._get("redis", "password", "REDIS_PASSWORD", "") or None
        )
        self.REDIS_DB = self._getint("redis", "db", "REDIS_DB", 0)
        self.REDIS_EXPIRE = self._getint("redis", "expire", "REDIS_EXPIRE", 3600)

        self.MILVUS_HOST = self._get(
            "milvus", "host", "MILVUS_HOST", "localhost"
        )
        self.MILVUS_PORT = self._get("milvus", "port", "MILVUS_PORT", "19530")
        self.MILVUS_DATABASE_NAME = self._get(
            "milvus", "database_name", "MILVUS_DATABASE_NAME", "itcast"
        )
        self.MILVUS_COLLECTION_NAME = self._get(
            "milvus", "collection_name", "MILVUS_COLLECTION_NAME", "edurag_final"
        )

        self.MODEL_DEVICE = self._get(
            "models", "device", "MODEL_DEVICE", "cpu"
        ).lower()
        if self.MODEL_DEVICE not in {"auto", "cpu", "mps", "cuda"}:
            raise ValueError("models.device 必须是 auto、cpu、mps 或 cuda")

        self.LLM_MODEL = self._get("llm", "model", "LLM_MODEL", "qwen-plus")
        self.DASHSCOPE_API_KEY = self._get(
            "llm", "dashscope_api_key", "DASHSCOPE_API_KEY", ""
        )
        self.DASHSCOPE_BASE_URL = self._get(
            "llm",
            "dashscope_base_url",
            "DASHSCOPE_BASE_URL",
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
        )

        self.PARENT_CHUNK_SIZE = self._getint(
            "retrieval", "parent_chunk_size", "PARENT_CHUNK_SIZE", 1200
        )
        self.CHILD_CHUNK_SIZE = self._getint(
            "retrieval", "child_chunk_size", "CHILD_CHUNK_SIZE", 300
        )
        self.CHUNK_OVERLAP = self._getint(
            "retrieval", "chunk_overlap", "CHUNK_OVERLAP", 50
        )
        self.RETRIEVAL_K = self._getint(
            "retrieval", "retrieval_k", "RETRIEVAL_K", 3
        )
        self.CANDIDATE_M = self._getint(
            "retrieval", "candidate_m", "CANDIDATE_M", 2
        )

        raw_sources = self._get(
            "app",
            "valid_sources",
            "VALID_SOURCES",
            '["ai", "java", "test", "ops", "bigdata"]',
        )
        try:
            sources = json.loads(raw_sources)
        except json.JSONDecodeError as exc:
            raise ValueError("app.valid_sources 必须是 JSON 字符串数组") from exc
        if not isinstance(sources, list) or not all(
            isinstance(item, str) for item in sources
        ):
            raise ValueError("app.valid_sources 必须是字符串数组")
        self.VALID_SOURCES = sources
        self.CUSTOMER_SERVICE_PHONE = self._get(
            "app", "customer_service_phone", "CUSTOMER_SERVICE_PHONE", "12345678"
        )

        log_value = self.config.get("logger", "log_file", fallback="logs/app.log")
        log_path = Path(log_value)
        self.LOG_FILE = str(log_path if log_path.is_absolute() else PROJECT_ROOT / log_path)

    def _get(
        self, section: str, option: str, environment: str, fallback: str
    ) -> str:
        env_value = os.getenv(environment)
        if env_value is not None:
            return env_value
        return self.config.get(section, option, fallback=fallback)

    def _getint(
        self, section: str, option: str, environment: str, fallback: int
    ) -> int:
        value = os.getenv(environment)
        if value is not None:
            return int(value)
        return self.config.getint(section, option, fallback=fallback)

    def require_llm_api_key(self) -> str:
        """返回大模型密钥；未配置时给出可执行的错误提示。"""
        if not self.DASHSCOPE_API_KEY:
            raise RuntimeError(
                "尚未配置 DASHSCOPE_API_KEY，请复制 .env.example 为 .env 后填写密钥"
            )
        return self.DASHSCOPE_API_KEY


config = Config()


if __name__ == "__main__":
    print(f"项目目录: {config.PROJECT_ROOT}")
    print(f"MySQL: {config.MYSQL_HOST}:{config.MYSQL_PORT}")
    print(f"Redis: {config.REDIS_HOST}:{config.REDIS_PORT}")
    print(f"Milvus: {config.MILVUS_HOST}:{config.MILVUS_PORT}")
