# AGENTS.md - Guidelines for AI Coding Agents

## Project Overview

Python 3.14+ asyncio library for Whirlpool 6th Sense appliances. Package `whirlpool_sixth_sense`, imported as `whirlpool`.

## Build & Development Commands

```bash
pip install -r requirements-dev.txt
pytest --log-cli-level=debug
prek --all-files  # Lint, format, type-check
```

## Code Style Guidelines

- Use relative imports within `whirlpool`
- Enum members are PascalCase (`Mode.Cool`)
- Use full type annotations throughout
- Comments explain *why*, not *what*; don't repeat what the code already says

### Async Patterns
- Use `asyncio.timeout` for request timeouts
- Pass session objects rather than creating new ones

### Error Handling
- Use custom exceptions for specific error cases (e.g., `AccountLockedError`)
- Setters/commands return `False` on recoverable failures; raise for invalid arguments and auth errors
- HTTP API requests retry `REQUEST_RETRY_COUNT` times (`whirlpool/httpapi/appliance.py`)

### Logging
- Define module-level logger: `LOGGER = logging.getLogger(__name__)`
- Use `%`-style formatting in log calls, not f-strings

### Class Design
- Use `@property` for computed values, `@dataclass` for data containers
- Appliance attributes: avoid raw strings; use an `Enum` whenever the set of values is fixed
- In `whirlpool/awsiot/`, gate capability-dependent setters/commands with `gated_set` (`awsiot/appliance.py`); don't hand-roll support checks

## Testing Guidelines

- Async tests need no marker (`asyncio_mode = auto`)
- Mock HTTP with `aiointercept`; see `tests/test_auth.py` for the pattern
- Use `pytest.mark.parametrize` where possible to avoid duplicated tests
