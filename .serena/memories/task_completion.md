# Completion gates
- Run `make test`: Ruff format/check, strict mypy, Node tests, frontend build, then full pytest.
- Run `make security`: Bandit must emit no findings.
- Run `uv lock --check && .venv/bin/python -m build`.
- Run `make app` and validate its Info.plist and executable launcher.
- Run `gesture-command doctor` on the target Mac; report camera, Accessibility, API port, display, model, and service results separately.
- Review `git diff --check` and require `git status --short` to be empty.
- Hardware tests must be explicitly marked performed or not performed; synthetic landmarks and blank-frame MediaPipe benchmarks do not count as camera/gesture/input hardware validation.
- Do not install a LaunchAgent or change the user's API port merely to make validation pass if another user service is already present.