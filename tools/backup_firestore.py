"""Резервная копия всех коллекций Firestore в локальный JSON.

Использование: python tools/backup_firestore.py [путь_к_файлу]
По умолчанию: backups/<дата-время>.json (папка исключена из Git).
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import repository  # noqa: E402

COLLECTIONS = [
    "users", "clients", "vehicles", "work_catalog",
    "parts", "stock_movements", "requests", "payments",
]


def main():
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else (
        ROOT / "backups" / f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.json"
    )
    data = {name: list(repository.docs(name)) for name in COLLECTIONS}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8"
    )
    print("Резервная копия сохранена:", output)
    for name, items in data.items():
        print(f"  {name}: {len(items)}")


if __name__ == "__main__":
    main()
