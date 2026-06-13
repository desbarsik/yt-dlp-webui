import asyncio
import json
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from config import load_config, save_config
from downloader import (
    active_task_info,
    active_tasks,
    cancel_download,
    cleanup_mp3_temp_files,
    completed_tasks,
    extract_output_path,
    parse_progress,
    start_download,
)
from history import add_record, clear_history, load_history

app = FastAPI(title="yt-dlp Web UI")
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse("static/index.html")


@app.get("/ping")
def ping() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return load_config()


@app.post("/api/settings")
async def post_settings(request: Request) -> dict[str, str]:
    data = await request.json()
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Invalid settings payload")

    save_config(data)
    return {"status": "saved"}


@app.get("/api/history")
def get_history() -> list[dict[str, str]]:
    return load_history()


@app.delete("/api/history")
def delete_history() -> dict[str, str]:
    clear_history()
    return {"status": "cleared"}


@app.post("/api/download")
async def download(request: Request) -> dict[str, str]:
    body = await request.json()
    url = str(body.get("url", "")).strip()
    fmt = str(body.get("format", "mp4_1080p"))
    playlist = bool(body.get("playlist", False))

    if not url:
        raise HTTPException(status_code=400, detail="URL не указан")

    task_id = start_download(url, fmt, playlist)
    return {"task_id": task_id}


@app.get("/api/progress/{task_id}")
async def progress(task_id: str) -> StreamingResponse:
    async def event_stream():
        completed_task = completed_tasks.pop(task_id, None)
        if completed_task:
            output_path = completed_task.get("output_path", "")
            yield sse({"line": completed_task.get("message", "Файл уже скачан")})
            removed_files = cleanup_mp3_temp_files(output_path)
            if removed_files:
                yield sse({"line": "Удалены временные файлы: " + ", ".join(removed_files)})
            add_record(completed_task["url"], completed_task["format"])
            yield sse({"done": True, "output_path": output_path})
            return

        process = active_tasks.get(task_id)
        if not process or not process.stdout:
            yield sse({"error": "Задача не найдена"})
            return

        loop = asyncio.get_running_loop()
        output_path = ""
        friendly_error = ""

        while True:
            line = await loop.run_in_executor(None, process.stdout.readline)
            if not line:
                break

            line = line.strip()
            if line:
                output_path = extract_output_path(line) or output_path
                lower_line = line.lower()
                if (
                    "[winerror 32]" in lower_line
                    or "used by another process" in lower_line
                    or "permission denied" in lower_line
                    or "error opening output files" in lower_line
                    or "занят другим процессом" in lower_line
                ):
                    friendly_error = (
                        "Не удалось обновить существующий MP3. "
                        "Файл уже может быть готов, но метаданные или обложка не были перезаписаны."
                    )

                payload: dict[str, Any] = {"line": line}
                payload.update(parse_progress(line))
                yield sse(payload)

        return_code = await loop.run_in_executor(None, process.wait)
        active_tasks.pop(task_id, None)
        task_info = active_task_info.pop(task_id, {})

        if return_code == 0:
            if task_info:
                add_record(task_info["url"], task_info["format"])
                if task_info["format"] == "mp3":
                    removed_files = cleanup_mp3_temp_files(output_path)
                    if removed_files:
                        yield sse(
                            {
                                "line": "Удалены временные файлы: "
                                + ", ".join(removed_files)
                            }
                        )
            yield sse({"done": True, "output_path": output_path})
        else:
            yield sse(
                {
                    "done": True,
                    "error": friendly_error
                    or f"yt-dlp завершился с кодом {return_code}",
                }
            )

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.delete("/api/cancel/{task_id}")
def cancel(task_id: str) -> dict[str, bool]:
    return {"cancelled": cancel_download(task_id)}


def sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8008, reload=True)
