"""Нарезка текста на чанки с перекрытием (overlap).

Алгоритм: делим на абзацы -> склеиваем в чанки до chunk_size символов,
между соседними чанками оставляем overlap символов хвоста предыдущего.
Так границы предложений не «разрывают» смысл, а контекст не теряется.
"""
import re


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+", text)
    return [p for p in parts if p.strip()]


def chunk_text(text: str, chunk_size: int = 800, chunk_overlap: int = 150) -> list[str]:
    """Разбить текст на чанки. Пустые/короткие строки отбрасываются."""
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        # Длинный абзац режем по предложениям
        pieces = [para] if len(para) <= chunk_size else _sentences(para)
        for piece in pieces:
            if len(current) + len(piece) + 2 <= chunk_size:
                current = f"{current}\n\n{piece}" if current else piece
            else:
                if current:
                    chunks.append(current)
                    # хвост предыдущего чанка для контекста
                    tail = current[-chunk_overlap:] if chunk_overlap > 0 else ""
                    current = f"{tail}\n\n{piece}" if tail else piece
                else:
                    # один предмет длиннее чанка — режем жёстко с перекрытием
                    start = 0
                    while start < len(piece):
                        chunks.append(piece[start:start + chunk_size])
                        start += chunk_size - chunk_overlap
                    current = ""

    if current:
        chunks.append(current)
    return [c.strip() for c in chunks if c.strip()]