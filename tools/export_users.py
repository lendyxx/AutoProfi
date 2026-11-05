"""Экспорт пользователей из Firestore в локальный JSON (без записи в базу).

Использование: python tools/export_users.py [путь_к_файлу]
По умолчанию: exports/users.json (папка исключена из Git).
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import repository  # noqa: E402


def main():
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "exports" / "users.json"
    users = list(repository.docs("users"))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(users, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8"
    )
    print(f"Экспортировано пользователей: {len(users)} -> {output}")


if __name__ == "__main__":
    main()
