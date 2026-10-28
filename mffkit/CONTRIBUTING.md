# Contributing to mffkit

## Development
```bash
cd mffkit
uv sync  # or pip install -e ".[dev]"
pytest
```

## Guidelines
- Keep ReCodEx integration read-only and rate-limited.
- SIS automation must remain behind default-off flags with no credential automation.
- Add tests for scholarship rules when updating thresholds.
