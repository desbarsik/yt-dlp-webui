import json
from datetime import datetime
from pathlib import Path

HISTORY_FILE = Path("history.json")
MAX_RECORDS = 50


def load_history() -> list[dict[str, str]]:
    if not HISTORY_FILE.exists():
        return []

    with HISTORY_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def add_record(url: str, fmt: str, title: str = "") -> None:
    records = load_history()
    records.insert(
        0,
        {
            "url": url,
            "format": fmt,
            "title": title,
            "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        },
    )

    with HISTORY_FILE.open("w", encoding="utf-8") as file:
        json.dump(records[:MAX_RECORDS], file, ensure_ascii=False, indent=2)


def clear_history() -> None:
    with HISTORY_FILE.open("w", encoding="utf-8") as file:
        json.dump([], file, ensure_ascii=False, indent=2)
