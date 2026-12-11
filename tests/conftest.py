import threading

import click
import click.globals
import pytest
from click.testing import CliRunner

from rc_clique import CliqueGroup


@pytest.fixture(scope='function')
def runner():
    return CliRunner()


@pytest.fixture(scope='function')
def group():
    @click.group(cls=CliqueGroup)
    def group():
        pass

    return group


@pytest.fixture(autouse=True)
def isolated_click_context(monkeypatch):
    """Give each test an empty click context stack.

    Runners such as mutmut are click applications that call pytest in-process, so their own
    click Context would otherwise be visible to ``click.get_current_context()`` inside tests.
    """
    monkeypatch.setattr(click.globals, '_local', threading.local())
