.PHONY: start docs test lint lock
RUN = uv run --no-project --python 3.13 --with-requirements requirements.lock --with pytest==9.2.0 python

start: docs ## Build the docs, then build and start KnockBot
	docker compose up --build

docs: ## Rebuild the pages in docs/ from the code (needs uv)
	$(RUN) -m docgen

test: ## Run the tests (needs uv)
	$(RUN) -m pytest

lint: ## Look for mistakes in the Python code (needs uv)
	uvx ruff check

lock: ## Write requirements.lock again after changing requirements.txt (needs uv)
	uv pip compile requirements.txt --python-version 3.13 --universal --generate-hashes --custom-compile-command "make lock" -o requirements.lock -q
