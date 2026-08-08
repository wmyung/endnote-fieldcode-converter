.PHONY: install test lint verify schemas serve release
install:
	python -m pip install -e ".[dev]"
test:
	python -m pytest
lint:
	python -m compileall -q src tests scripts
verify:
	python scripts/verify_build.py
schemas:
	python scripts/generate_schemas.py
serve:
	ensf serve
release:
	python scripts/make_release.py
