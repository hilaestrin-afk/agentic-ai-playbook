.PHONY: install test lint fetch-snapshot demo digest digest-dry release-notes release-notes-dry triage triage-dry

install:
	pip install -e ".[dev]"

test:
	pytest tests/ -v

lint:
	python -m py_compile common/*.py delivery_digest/*.py release_notes/*.py feedback_triage/*.py cli/*.py

fetch-snapshot:
	python -m common.github_client --fetch-snapshot

digest:
	ops digest --days 7

digest-dry:
	ops digest --days 7 --dry-run --offline

release-notes:
	ops release-notes --from $(FROM) --to $(TO)

release-notes-dry:
	ops release-notes --from v3.99.9 --to v3.100.1 --dry-run --offline

triage:
	ops triage

triage-dry:
	ops triage --dry-run --offline

# All three tools on saved data: no API key, no network. Output in demo_output/
demo: digest-dry release-notes-dry triage-dry
