import click
import pytest
from click.testing import CliRunner

from rc_clique import CliqueGroup


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def group():
    @click.group(cls=CliqueGroup)
    def group():
        pass

    return group
