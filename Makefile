IMAGE ?= shop-api:local

.PHONY: install lint test build scan run

install:
	pip install -r requirements.txt -r requirements-dev.txt

lint:
	ruff check .
	ruff format --check .

test:
	pytest --cov=app --cov-report=term-missing --cov-fail-under=80

build:
	docker build --build-arg GIT_SHA=$$(git rev-parse --short HEAD) -t $(IMAGE) .

scan: build
	trivy image --severity HIGH,CRITICAL --ignore-unfixed $(IMAGE)

run:
	docker compose up --build
