# Удобные команды. Запуск: make <цель>
# (в Windows при наличии make; иначе выполняй команды вручную из README)

.PHONY: install run ingest test docker-up docker-down clean

install:           ## Установить зависимости в виртуальное окружение
	python -m venv .venv
	.venv/Scripts/pip install -r requirements.txt   # Windows
	@echo "Активируй окружение: .venv\\Scripts\\activate"

run:               ## Запустить сервер + веб-интерфейс (http://localhost:8000)
	uvicorn app.main:app --reload

ingest:            ## Проиндексировать документы из DATA_DIR
	python scripts/ingest_cli.py

test:              ## Прогнать тесты
	pytest tests/ -v

docker-up:         ## Собрать и запустить в Docker
	docker compose up --build

docker-down:       ## Остановить Docker
	docker compose down

clean:             ## Удалить кэш и артефакты
	rm -rf .pytest_cache __pycache__ app/__pycache__ tests/__pycache__