"""Тесты нарезки на чанки. Запуск: pytest tests/ -v"""
from app.chunking import chunk_text


def test_short_text_single_chunk():
    assert chunk_text("Короткий текст.") == ["Короткий текст."]


def test_empty_text():
    assert chunk_text("") == []
    assert chunk_text("   \n  ") == []


def test_chunks_respect_size():
    text = "Предложение номер один. ".join(str(i) for i in range(200))
    chunks = chunk_text(text, chunk_size=300, chunk_overlap=50)
    assert len(chunks) > 1
    # ни один чанк не сильно длиннее лимита (кроме последнего хвоста overlap)
    assert all(len(c) <= 300 + 50 + 10 for c in chunks)


def test_overlap_preserved():
    text = "A" * 100 + " B" * 200
    chunks = chunk_text(text, chunk_size=200, chunk_overlap=40)
    if len(chunks) >= 2:
        # хвост первого чанка присутствует в начале второго
        tail = chunks[0][-40:]
        assert tail in chunks[1]


def test_paragraphs_not_lost():
    text = "\n\n".join(f"Абзац {i}: " + "слово " * 50 for i in range(10))
    chunks = chunk_text(text, chunk_size=400, chunk_overlap=80)
    joined = " ".join(chunks)
    for i in range(10):
        assert f"Абзац {i}:" in joined