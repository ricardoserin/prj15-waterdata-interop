.PHONY: help up down logs reset-demo test test-backend test-frontend test-e2e lint dev-backend dev-frontend

help:
	@echo "up            Construye y levanta todo con Docker (http://localhost:8080)"
	@echo "down          Detiene los contenedores (conserva datos)"
	@echo "logs          Muestra logs del backend"
	@echo "reset-demo    Regenera los datos sintéticos dentro del contenedor"
	@echo "test          Pruebas de backend y frontend (local, sin Docker)"
	@echo "test-e2e      Pruebas de navegador contra la app levantada (E2E_BASE_URL)"
	@echo "dev-backend   Backend con recarga en :8000 (requiere PostgreSQL+PostGIS local)"
	@echo "dev-frontend  Frontend Vite en :5173 con proxy a :8000"

up:
	@test -f .env || cp .env.example .env
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f backend

reset-demo:
	docker compose exec backend python -m app.seed.run --reset-synthetic

test: test-backend test-frontend

test-backend:
	cd backend && python -m pytest

test-frontend:
	cd frontend && npm test

test-e2e:
	python -m pytest e2e -q

lint:
	cd backend && ruff check app tests alembic && ruff format --check app tests alembic
	cd frontend && npx tsc -b

dev-backend:
	cd backend && alembic upgrade head && python -m app.seed.run && uvicorn app.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev
