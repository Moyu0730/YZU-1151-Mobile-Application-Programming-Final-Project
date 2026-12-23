## Summary

<!-- What does this PR change and why? -->

## Role

- [ ] A (core, web UI, repo config)
- [ ] B (tools)
- [ ] C (mcp)
- [ ] D (agents, skills)
- [ ] E (workflows)

## How to test

<!-- Commands a reviewer can run, e.g. pytest tests/test_checker.py -->

## Checklist

- [ ] Only files owned by my role are changed (see README "Team Roles and Planned Files")
- [ ] Module interfaces and the Paper data model are unchanged
- [ ] Names follow README "Naming Conventions"; no Chinese characters in any file
- [ ] New non-trivial logic has a test in `tests/`
- [ ] `pre-commit run --all-files` and `pytest` pass locally
- [ ] No `.env`, `output/`, `session*.json`, `agent-file-memory/` or `__pycache__/` committed
- [ ] Generated papers keep the watermark and cite only fictional journals and authors
- [ ] A new entry is added at the top of README.md
