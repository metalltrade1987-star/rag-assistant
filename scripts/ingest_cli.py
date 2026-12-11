"""CLI для индексации папки документов.

Запуск:
    python scripts/ingest_cli.py ./data/examples
    python scripts/ingest_cli.py ~/мои/документы
"""
import sys
from pathlib import Path

import sys
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.pipeline import RAGPipeline  # noqa: E402


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else "./data/docs"
    if not Path(folder).exists():
        print(f"Папка не найдена: {folder}")
        sys.exit(1)

    print(f"Индексирую {folder} …")
    pipe = RAGPipeline()
    stats = pipe.ingest_folder(folder)
    print(f"Готово: файлов {stats['files']}, чанков {stats['chunks']}, всего в базе {pipe.indexed_chunks()}")
    if stats["skipped"]:
        print("Пропущено файлы:")
        for s in stats["skipped"]:
            print("  -", s)


if __name__ == "__main__":
    main()