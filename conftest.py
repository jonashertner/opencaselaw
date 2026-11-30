"""Repo-wide pytest fixtures. A file here also covers the root test_*.py files,
which tests/conftest.py does not reach."""
import pytest


@pytest.fixture(autouse=True)
def _no_early_stats_push(monkeypatch):
    """Never let a test build publish its stats (CLAUDE.md: tests stay offline).

    A swap with OCL_EARLY_STATS_PUSH=1 commits docs/stats.json and pushes main.
    publish.step_2_build_fts5 sets it with setdefault, and a test driving that
    step used to leak it into the rest of the process: on 2026-10-30 a later
    test file's real builds made 22 such commits, and only a stale local main
    kept the pushes from landing (on 2026-10-02 they landed). setenv records
    the original, so teardown also undoes whatever a test sets. Tests of the
    flag itself set it themselves; their value wins."""
    monkeypatch.setenv("OCL_EARLY_STATS_PUSH", "0")


@pytest.fixture(autouse=True)
def _isolated_coverage_db(monkeypatch, tmp_path):
    """Keep scraper runs in tests out of the real state/coverage.db.

    run_scraper._coverage_db_path ignores output_dir and defaults to
    <repo>/state/coverage.db, so every test that drove run_with_persistence
    wrote its dummy_* rows into the developer's real coverage DB (found
    2026-11-30: ~1,500 rows of dummy_cov / dummy_none_persist since 2026-06).
    Tests that need a specific path set the variable themselves; theirs wins."""
    monkeypatch.setenv("SWISS_CASELAW_COVERAGE_DB",
                       str(tmp_path / "coverage-test.db"))
