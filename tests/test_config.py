"""Тесты настроек (config.py) — без внешних зависимостей, кроме pytest.

Проверяют: сохранение в storage/settings.json, перечитывание на месте,
и что public_status() НЕ отдаёт секреты.

Запуск: pytest tests/test_config.py -v
"""
import json

import app.config as cfg


def test_save_and_reload(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    monkeypatch.setattr(cfg, "SETTINGS_FILE", f)

    cfg.save_user_settings({"llm_model": "test-model", "top_k": 7})

    assert cfg.settings.llm_model == "test-model"
    assert cfg.settings.top_k == 7
    data = json.loads(f.read_text(encoding="utf-8"))
    assert data["llm_model"] == "test-model"


def test_empty_values_not_saved(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    monkeypatch.setattr(cfg, "SETTINGS_FILE", f)

    cfg.save_user_settings({"llm_model": "keep-me"})
    cfg.save_user_settings({"llm_model": "", "top_k": None})   # пустое — игнорируется

    assert cfg.settings.llm_model == "keep-me"


def test_unknown_keys_ignored(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    monkeypatch.setattr(cfg, "SETTINGS_FILE", f)

    cfg.save_user_settings({"llm_model": "m1", "evil_key": "x", "chroma_dir": "/hack"})

    data = json.loads(f.read_text(encoding="utf-8"))
    assert "evil_key" not in data
    assert "chroma_dir" not in data          # вне белого списка — не сохраняем
    assert cfg.settings.chroma_dir != "/hack"


def test_public_status_has_no_secrets(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    monkeypatch.setattr(cfg, "SETTINGS_FILE", f)

    cfg.save_user_settings({"llm_api_key": "sk-super-secret"})
    st = cfg.public_status()

    assert "llm_api_key" not in st                    # ключа в статусе нет
    assert st["llm_api_key_set"] is True              # только факт наличия
    assert "super-secret" not in json.dumps(st)


def test_broken_settings_file_ignored(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    f.write_text("{это не json", encoding="utf-8")
    monkeypatch.setattr(cfg, "SETTINGS_FILE", f)

    cfg.reload_settings()   # не должен падать
    assert cfg.settings.llm_model  # осталось значение по умолчанию/env