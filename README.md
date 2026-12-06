# EduRAG Learning

这是按照课程材料补全的 EduRAG 集成问答项目。系统先用 MySQL FAQ + BM25 查询高频问题；未可靠命中时，再使用 BGE-M3、Milvus 混合检索、BGE-Reranker 和大模型生成答案。

## 当前包含的功能

- MySQL 中的 FAQ 建表、CSV 幂等导入和答案查询
- Redis 问题语料与答案缓存
- BM25 高频问题检索和 RAG 回退判断
- PDF、DOCX、Markdown 等课程文档加载与父子切块
- BGE-M3 稠密/稀疏嵌入
- Milvus 混合检索、学科过滤与 BGE 重排序
- BERT 查询分类和多种 RAG 检索策略
- MySQL 对话历史、FastAPI、WebSocket 流式输出和网页界面

## 1. 准备配置

项目使用现有的 Conda 环境：

```bash
conda activate EduRAG
```

如果本机还没有 `config.ini`：

```bash
cp config.example.ini config.ini
```

复制环境变量示例，并填写自己的 DashScope API Key：

```bash
cp .env.example .env
```

编辑 `.env`：

```text
DASHSCOPE_API_KEY=你的密钥
```

`.env`、`config.ini`、模型文件、日志和容器运行数据都不会提交到 Git。

## 2. 启动基础服务

当前电脑已经有本机 MySQL 和 Redis，因此默认只启动 Milvus、etcd、MinIO：

```bash
docker compose up -d
```

如果换到一台没有 Redis 的电脑，可让本项目同时启动 Redis：

```bash
docker compose --profile local-redis up -d
```

然后确保 `config.ini` 或 `.env` 中的 MySQL、Redis 账号和端口与本机一致。

## 3. 初始化数据

导入 MySQL FAQ。脚本只在 `jpkb` 表为空时导入，所以可以安全重复执行：

```bash
python -m mysql_qa.init_db
```

处理课程文档并写入 Milvus。文档按 `rag_qa/data/<学科>_data/` 组织：

```bash
python -m rag_qa.main --data-processing --data-dir rag_qa/data
```

写入使用 `upsert`，相同文本会更新，不会生成重复主键。

## 4. 启动项目

启动完整网页问答系统：

```bash
python app.py
```

浏览器访问：<http://127.0.0.1:8080>

只运行 MySQL FAQ 命令行版本：

```bash
python -m mysql_qa.main
```

运行完整命令行版本：

```bash
python -m new_main
```

## 5. 验证

```bash
python -m unittest discover -s tests -v
```

健康检查地址：<http://127.0.0.1:8080/health>

接口文档地址：<http://127.0.0.1:8080/docs>

## 主要目录

```text
base/                 配置、日志和兼容处理
mysql_qa/             MySQL、Redis、BM25 FAQ 问答
rag_qa/core/          文档处理、向量库、分类和 RAG 主流程
rag_qa/data/          待导入的课程文档
rag_qa/models/        本地模型（Git 忽略）
static/               网页前端
tests/                自动测试
app.py                Web 服务入口
new_main.py           FAQ + RAG 集成入口
docker-compose.yml    Milvus、etcd、MinIO及可选Redis
```
