.PHONY: help \
        install install-backend install-nurse install-examiner \
        dev dev-backend dev-nurse dev-examiner \
        build build-nurse build-examiner \
        lint lint-nurse lint-examiner \
        test clean \
        docker-build docker-up docker-down docker-logs

help:
	@echo "Nurse — cibles disponibles:"
	@echo "  make install           Installe les 3 sous-projets (backend + nurse + examiner)"
	@echo "  make install-backend   Installe le backend (poetry install)"
	@echo "  make install-nurse     Installe frontend-nurse (npm install)"
	@echo "  make install-examiner  Installe frontend-examiner (npm install)"
	@echo "  make dev               Lance backend (8001) + nurse (5173) + examiner (5174) en parallele"
	@echo "  make dev-backend       Lance uniquement le backend"
	@echo "  make dev-nurse         Lance uniquement frontend-nurse"
	@echo "  make dev-examiner      Lance uniquement frontend-examiner"
	@echo "  make build             Build les 2 frontends"
	@echo "  make lint              Lint les 2 frontends (oxlint)"
	@echo "  make test              Lance les tests backend (pytest)"
	@echo "  make clean             Supprime node_modules/dist/.venv des 3 sous-projets"
	@echo "  make docker-build      Build les images Docker des 3 sous-projets"
	@echo "  make docker-up         Lance les 3 sous-projets via docker compose"
	@echo "  make docker-down       Arrete les containers docker compose"
	@echo "  make docker-logs       Affiche les logs des containers docker compose"

install: install-backend install-nurse install-examiner

install-backend:
	cd backend && poetry install

install-nurse:
	cd frontend-nurse && npm install

install-examiner:
	cd frontend-examiner && npm install

dev:
	@echo "Demarrage backend (8001), nurse (5173), examiner (5174) - Ctrl+C pour tout arreter"
	@trap 'kill 0' EXIT INT TERM; \
	$(MAKE) dev-backend & \
	$(MAKE) dev-nurse & \
	$(MAKE) dev-examiner & \
	wait

dev-backend:
	cd backend && poetry run uvicorn app.main:app --reload --port 8001

dev-nurse:
	cd frontend-nurse && npm run dev

dev-examiner:
	cd frontend-examiner && npm run dev

build: build-nurse build-examiner

build-nurse:
	cd frontend-nurse && npm run build

build-examiner:
	cd frontend-examiner && npm run build

lint: lint-nurse lint-examiner

lint-nurse:
	cd frontend-nurse && npm run lint

lint-examiner:
	cd frontend-examiner && npm run lint

test:
	cd backend && poetry run pytest

clean:
	rm -rf frontend-nurse/node_modules frontend-nurse/dist
	rm -rf frontend-examiner/node_modules frontend-examiner/dist
	rm -rf backend/.venv

docker-build:
	docker compose build

docker-up:
	docker compose up --build

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f
