"""Загрузка текста из файлов разных форматов: txt, md, pdf, docx."""
from pathlib import Path

SUPPORTED = {".txt", ".md", ".pdf", ".docx"}


def load_text(path: str | Path) -> str:
    """Вернуть весь текст файла как одну строку. Бросает ValueError для неподдерживаемых форматов."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in SUPPORTED:
        raise ValueError(f"Неподдерживаемый формат: {p.name} (поддерживаются: {', '.join(sorted(SUPPORTED))})")

    if ext in (".txt", ".md"):
        return p.read_text(encoding="utf-8", errors="ignore")

    if ext == ".pdf":
        # PyMuPDF читает PDF с кастомными кодировками шрифтов корректно;
        # pypdf такие документы превращает в кракозябры — и RAG начинает
        # отвечать поверх мусора. Поэтому сначала PyMuPDF, потом pypdf.
        try:
            import pymupdf
            with pymupdf.open(str(p)) as doc:
                text = "\n\n".join(page.get_text() for page in doc)
            if text.strip():
                return text
        except Exception:
            pass
        from pypdf import PdfReader
        reader = PdfReader(str(p))
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)

    if ext == ".docx":
        import docx
        doc = docx.Document(str(p))
        return "\n\n".join(par.text for par in doc.paragraphs if par.text.strip())

    raise ValueError(f"Неизвестный формат: {ext}")