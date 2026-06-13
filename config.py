import json
from pathlib import Path
from typing import Any

CONFIG_FILE = Path("config.json")

DEFAULT_CONFIG: dict[str, Any] = {
    "output_dir": "downloads",
    "cookies_path": "",
    "default_format": "mp4_1080p",
    "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}


def load_config() -> dict[str, Any]:
    if not CONFIG_FILE.exists():
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()

    with CONFIG_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    config = DEFAULT_CONFIG.copy()
    config.update(data)
    return config


def save_config(data: dict[str, Any]) -> None:
    config = DEFAULT_CONFIG.copy()
    config.update(data)

    with CONFIG_FILE.open("w", encoding="utf-8") as file:
        json.dump(config, file, ensure_ascii=False, indent=2)
