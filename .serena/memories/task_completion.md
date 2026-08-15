# Completion gates
- `make lint`: Ruff format/check.
- `make typecheck`: mypy.
- `make test`: pytest unit/integration suite.
- `make frontend-test`: Node built-in frontend tests.
- `make frontend-build`: reproducible static dashboard build.
- `make build`: Python wheel/sdist plus frontend build.
- Review `git diff --check`, `git status --short`, and secret/security scans before delivery.
- Hardware tests must be explicitly marked performed or not performed; unit mocks do not count as macOS hardware validation.