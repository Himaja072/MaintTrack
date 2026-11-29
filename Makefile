.PHONY: help install demo test cov lint check clean

help:
	@echo "install  install the package with development dependencies"
	@echo "demo     run the full pipeline and write the deliverables to outputs/"
	@echo "test     run the test suite"
	@echo "cov      run the test suite with a coverage report"
	@echo "lint     run ruff"
	@echo "check    lint + tests"
	@echo "clean    remove generated data, outputs and caches"

install:
	python -m pip install -e ".[dev]"

demo:
	maintrack all

test:
	pytest

cov:
	pytest --cov=maintrack --cov-report=term-missing

lint:
	ruff check src tests

check: lint test

clean:
	rm -rf outputs/* data/raw/* data/processed/* .pytest_cache .coverage htmlcov build dist
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	touch outputs/.gitkeep data/raw/.gitkeep
