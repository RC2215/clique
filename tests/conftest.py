import logging
import threading

import click
import click.globals
import pytest
from click.testing import CliRunner

from rc_clique import CliqueGroup


@pytest.fixture(scope='function')
def runner():
    return CliRunner()


# REVIEW: new factory fixture, replacing the local `make_group` helpers of test_leader.py and test_logger.py
#         (they had the same name but different signatures). Keyword arguments go to `click.group`.
@pytest.fixture(scope='function')
def make_group():
    def make_group(**attrs):
        @click.group(cls=CliqueGroup, **attrs)
        def group():
            pass

        return group

    return make_group


# REVIEW: now built with `make_group`; same group as before.
@pytest.fixture(scope='function')
def group(make_group):
    return make_group()


# REVIEW: moved from test_logger.py (the write-tests skill puts the logging fixture here).
#         No longer autouse (test_logger.py opts in with `pytestmark`), and no longer stores a
#         `preexisting_handlers` attribute on the real root logger.
@pytest.fixture(scope='function')
def root_logger():
    """Restore the root logger's level and handlers after the test."""
    logger = logging.getLogger()
    level, handlers = logger.level, list(logger.handlers)
    yield logger
    for handler in list(logger.handlers):
        if handler not in handlers:
            logger.removeHandler(handler)
            handler.close()
    logger.setLevel(level)


# REVIEW: replaces the `added_handlers(logger, kind)` helper of test_logger.py; the handlers present before the test
#         are kept in the fixture instead of on the root logger.
@pytest.fixture(scope='function')
def added_handlers(root_logger):
    """Handlers of exactly ``kind`` added during the test (pytest installs its own subclasses on the root)."""
    handlers = list(root_logger.handlers)

    def added_handlers(kind=logging.StreamHandler):
        return [handler for handler in root_logger.handlers if type(handler) is kind and handler not in handlers]

    return added_handlers


# REVIEW: explicit `scope='function'`, like the other fixtures in this file.
@pytest.fixture(scope='function', autouse=True)
def isolated_click_context(monkeypatch):
    """Give each test an empty click context stack.

    Runners such as mutmut are click applications that call pytest in-process, so their own
    click Context would otherwise be visible to ``click.get_current_context()`` inside tests.
    """
    monkeypatch.setattr(click.globals, '_local', threading.local())
