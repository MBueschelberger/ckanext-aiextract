"""Unit tests for persisting job log records (StoringHandler -> logs table)."""

# pytest idioms: fixtures as arguments (also for side effects only), self-describing names
# pylint: disable=redefined-outer-name,unused-argument,missing-function-docstring

import logging

import pytest

from ckanext.aiextract import db, tasks


@pytest.fixture
def job_db(tmp_path, monkeypatch):
    """File-based SQLite job database; the module globals of ``db`` are restored afterwards.

    File-based, not in-memory: every connection is a separate one, so the test sees whether a
    write was committed or rolled back when its connection was closed.
    """
    for name in ("ENGINE", "_METADATA", "JOBS_TABLE", "METADATA_TABLE", "LOGS_TABLE"):
        monkeypatch.setattr(db, name, getattr(db, name))
    db.init(f"sqlite:///{tmp_path / 'jobs.db'}")
    yield
    db.ENGINE.dispose()


@pytest.fixture
def job_logger():
    """Logger writing to the job database through ``StoringHandler`` for job ``job-1``."""
    logger = logging.getLogger("ckanext.aiextract.tests.job-1")
    handler = tasks.StoringHandler("job-1", {})
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    yield logger
    logger.removeHandler(handler)


def test_storing_handler_commits_log_records(job_db, job_logger):
    """Log records must survive closing the connection (SQLAlchemy 2 has no autocommit)."""
    db.add_pending_job("job-1", job_type="aiextract")

    job_logger.info("extracted %s pages", 3)
    job_logger.error("upload failed")

    logs = db.get_job("job-1")["logs"]
    assert [(log["level"], log["message"]) for log in logs] == [
        ("INFO", "extracted 3 pages"),
        ("ERROR", "upload failed"),
    ]


def test_database_connection_rolls_back_on_error(job_db):
    db.add_pending_job("job-1", job_type="aiextract")

    with pytest.raises(RuntimeError):
        with tasks.database_connection() as conn:
            conn.execute(db.LOGS_TABLE.insert().values(job_id="job-1", message="partial"))
            raise RuntimeError("boom")

    assert not db.get_job("job-1")["logs"]
