import locale
import os
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any

from config import load_config

active_tasks: dict[str, subprocess.Popen[str]] = {}
active_task_info: dict[str, dict[str, str]] = {}
completed_tasks: dict[str, dict[str, str]] = {}

FORMAT_MAP: dict[str, list[str]] = {
    "mp4_1080p": [
        "-f",
        "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
        "--merge-output-format",
        "mp4",
    ],
    "mp4_720p": ["-f", "best[height<=720]", "--merge-output-format", "mp4"],
    "mp3": [
        "-x",
        "--audio-format",
        "mp3",
        "--audio-quality",
        "0",
        "--restrict-filenames",
        "--embed-thumbnail",
        "--convert-thumbnails",
        "jpg",
        "--add-metadata",
        "--ppa",
        "EmbedThumbnail+ffmpeg_o:-id3v2_version 3",
    ],
    "flac": ["-x", "--audio-format", "flac", "--audio-quality", "0"],
}

PROGRESS_RE = re.compile(
    r"\[download\]\s+(?P<percent>\d+(?:\.\d+)?)%.*?(?:at\s+(?P<speed>[^\s]+/s))?"
)

TEMP_SUFFIXES = (".jpg", ".jpeg", ".webp", ".webm", ".m4a", ".temp.mp3")
MIN_READY_MP3_BYTES = 1024 * 1024


def build_command(url: str, fmt: str, playlist: bool) -> list[str]:
    config = load_config()
    command = ["yt-dlp"]

    user_agent = str(config.get("user_agent") or "").strip()
    if user_agent:
        command += ["--user-agent", user_agent]

    command += ["--js-runtimes", "node"]

    cookies_path = str(config.get("cookies_path") or "").strip()
    if cookies_path:
        command += ["--cookies", cookies_path]

    command.append("--yes-playlist" if playlist else "--no-playlist")
    command += FORMAT_MAP.get(fmt, FORMAT_MAP["mp4_1080p"])

    output_dir = Path(str(config.get("output_dir") or "downloads"))
    output_dir.mkdir(parents=True, exist_ok=True)
    output_name = (
        "%(playlist_index)s - %(title)s-%(id)s.%(ext)s"
        if playlist
        else "%(title)s-%(id)s.%(ext)s"
    )
    command += ["-o", str(output_dir / output_name)]

    command += ["--newline", "--no-color"]
    command.append(url)
    return command


def get_output_template(playlist: bool) -> Path:
    config = load_config()
    output_dir = Path(str(config.get("output_dir") or "downloads"))
    output_dir.mkdir(parents=True, exist_ok=True)
    output_name = (
        "%(playlist_index)s - %(title)s-%(id)s.%(ext)s"
        if playlist
        else "%(title)s-%(id)s.%(ext)s"
    )
    return output_dir / output_name


def resolve_existing_mp3(url: str, playlist: bool) -> Path | None:
    if playlist:
        return None

    config = load_config()
    output_template = get_output_template(playlist)
    command = ["yt-dlp"]

    user_agent = str(config.get("user_agent") or "").strip()
    if user_agent:
        command += ["--user-agent", user_agent]

    command += ["--js-runtimes", "node"]

    cookies_path = str(config.get("cookies_path") or "").strip()
    if cookies_path:
        command += ["--cookies", cookies_path]

    command += [
        "--no-playlist",
        "--restrict-filenames",
        "--get-filename",
        "-o",
        str(output_template),
        url,
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding=locale.getpreferredencoding(False) or "utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None

    if result.returncode != 0:
        return None

    filename = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
    if not filename:
        return None

    candidate = Path(filename).with_suffix(".mp3")
    if not candidate.exists():
        return None

    try:
        if candidate.stat().st_size >= MIN_READY_MP3_BYTES:
            return candidate
    except OSError:
        return None

    cleanup_mp3_temp_files(str(candidate))
    try:
        candidate.unlink()
    except OSError:
        pass
    return None


def parse_progress(line: str) -> dict[str, Any]:
    match = PROGRESS_RE.search(line)
    if not match:
        return {}

    progress: dict[str, Any] = {"percent": float(match.group("percent"))}
    if match.group("speed"):
        progress["speed"] = match.group("speed")
    return progress


def extract_output_path(line: str) -> str:
    quoted_path = re.search(r'"([A-Za-z]:\\[^"]+\.mp3)"', line)
    if quoted_path:
        return quoted_path.group(1)

    downloaded_path = re.search(r"\[download\]\s+(.+?\.mp3) has already been downloaded", line)
    if downloaded_path:
        return downloaded_path.group(1).strip()

    destination_path = re.search(r"\[ExtractAudio\]\s+Destination:\s+(.+?\.mp3)", line)
    if destination_path:
        return destination_path.group(1).strip()

    return ""


def cleanup_mp3_temp_files(output_path: str) -> list[str]:
    if not output_path:
        return []

    final_path = Path(output_path)
    if final_path.suffix.lower() != ".mp3":
        return []

    removed: list[str] = []
    base_path = final_path.with_suffix("")
    for suffix in TEMP_SUFFIXES:
        temp_path = Path(f"{base_path}{suffix}")
        if temp_path == final_path or not temp_path.exists() or not temp_path.is_file():
            continue

        try:
            temp_path.unlink()
            removed.append(str(temp_path))
        except OSError:
            continue

    return removed


def start_download(url: str, fmt: str, playlist: bool) -> str:
    task_id = str(uuid.uuid4())

    if fmt == "mp3":
        existing_mp3 = resolve_existing_mp3(url, playlist)
        if existing_mp3:
            completed_tasks[task_id] = {
                "url": url,
                "format": fmt,
                "output_path": str(existing_mp3),
                "message": f"Файл уже скачан: {existing_mp3}",
            }
            return task_id

    command = build_command(url, fmt, playlist)
    creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    output_encoding = locale.getpreferredencoding(False) or "utf-8"
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = output_encoding

    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding=output_encoding,
        errors="replace",
        env=env,
        creationflags=creationflags,
    )
    active_tasks[task_id] = process
    active_task_info[task_id] = {"url": url, "format": fmt}
    return task_id


def cancel_download(task_id: str) -> bool:
    process = active_tasks.pop(task_id, None)
    active_task_info.pop(task_id, None)
    if not process:
        return False

    process.terminate()
    return True
