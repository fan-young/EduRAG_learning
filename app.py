"""EduRAG 的 FastAPI 与 WebSocket 服务入口。"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.websockets import WebSocketDisconnect, WebSocketState

from new_main import IntegratedQASystem


PROJECT_ROOT = Path(__file__).resolve().parent
STATIC_DIR = PROJECT_ROOT / "static"

GREETING_PATTERNS = (
    (r"^(你好|您好|hi|hello)", "你好！我是黑马程序员学习助手，很高兴为你服务！"),
    (r"^(你是谁|您是谁|你叫什么|你的名字|who are you)", "我是你的智能学习助手，可以解答 IT 学习问题。"),
    (r"^(在吗|在不在|有人吗)", "我在，随时可以为你解答问题。"),
)


class QueryRequest(BaseModel):
    query: str
    source_filter: Optional[str] = None
    session_id: Optional[str] = None


def check_greeting(query: str):
    text = (query or "").strip()
    for pattern, response in GREETING_PATTERNS:
        if re.match(pattern, text, re.IGNORECASE):
            return response
    return None


def create_app(qa_system=None):
    """创建应用；测试时可以注入不连接外部服务的问答系统。"""

    @asynccontextmanager
    async def lifespan(application):
        application.state.qa_system = qa_system or IntegratedQASystem()
        try:
            yield
        finally:
            close = getattr(application.state.qa_system, "close", None)
            if close:
                close()

    application = FastAPI(
        title="EduRAG 问答系统 API",
        description="融合 MySQL FAQ 与 Milvus 文档知识库的智能问答系统",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def system(request: Request):
        return request.app.state.qa_system

    @application.get("/")
    async def read_root():
        return FileResponse(STATIC_DIR / "index.html")

    @application.post("/api/create_session")
    async def create_session():
        return {"session_id": str(uuid.uuid4())}

    @application.get("/api/history/{session_id}")
    async def get_history(session_id: str, request: Request):
        return {
            "session_id": session_id,
            "history": system(request).get_session_history(session_id),
        }

    @application.delete("/api/history/{session_id}")
    async def clear_history(session_id: str, request: Request):
        if system(request).clear_session_history(session_id):
            return {"status": "success", "message": "历史记录已清除"}
        raise HTTPException(status_code=500, detail="清除历史记录失败")

    @application.post("/api/query")
    async def query(body: QueryRequest, request: Request):
        started = time.time()
        session_id = body.session_id or str(uuid.uuid4())
        greeting = check_greeting(body.query)
        if greeting:
            return {
                "answer": greeting,
                "is_streaming": False,
                "session_id": session_id,
                "processing_time": time.time() - started,
            }

        qa = system(request)
        answer, need_rag = qa.bm25_search.search(
            body.query, threshold=0.85
        )
        if answer:
            qa.update_session_history(session_id, body.query, answer)
        return {
            "answer": answer if answer else "请使用 WebSocket 接口获取流式响应",
            "is_streaming": bool(need_rag and not answer),
            "session_id": session_id,
            "processing_time": time.time() - started,
        }

    @application.websocket("/api/stream")
    async def websocket_endpoint(websocket: WebSocket):
        await websocket.accept()
        qa = websocket.app.state.qa_system
        try:
            while True:
                payload = json.loads(await websocket.receive_text())
                query_text = str(payload.get("query") or "").strip()
                if not query_text:
                    await websocket.send_json({"type": "error", "error": "请输入问题"})
                    continue
                source_filter = payload.get("source_filter")
                session_id = payload.get("session_id") or str(uuid.uuid4())
                started = time.time()
                await websocket.send_json({"type": "start", "session_id": session_id})

                greeting = check_greeting(query_text)
                if greeting:
                    await websocket.send_json(
                        {"type": "token", "token": greeting, "session_id": session_id}
                    )
                else:
                    for token, is_complete in qa.query(
                        query_text,
                        source_filter=source_filter,
                        session_id=session_id,
                    ):
                        if token:
                            await websocket.send_json(
                                {
                                    "type": "token",
                                    "token": token,
                                    "session_id": session_id,
                                }
                            )
                        if is_complete:
                            break

                await websocket.send_json(
                    {
                        "type": "end",
                        "session_id": session_id,
                        "is_complete": True,
                        "processing_time": time.time() - started,
                    }
                )
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            if websocket.client_state == WebSocketState.CONNECTED:
                await websocket.send_json({"type": "error", "error": str(exc)})

    @application.get("/health")
    async def health_check(request: Request):
        return {
            "status": "healthy",
            "ready": hasattr(request.app.state, "qa_system"),
        }

    @application.get("/api/sources")
    async def get_sources(request: Request):
        return {"sources": system(request).config.VALID_SOURCES}

    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8080")),
        reload=False,
    )
