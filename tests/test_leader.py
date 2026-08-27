import click
import pytest

from rc_clique import CliqueException, CliqueGroup, Leader, pass_leader


class TechLead(Leader):
    pass


class Administrator:
    pass


@pytest.mark.parametrize('invalid_leader_class', [Administrator, Leader(), 'Leader', None])
def test_invalid_leader_class(invalid_leader_class):
    with pytest.raises(CliqueException, match=f'must be a subclass of {Leader}'):

        @click.group(cls=CliqueGroup, leader_class=invalid_leader_class)
        def group():
            pass


@pytest.mark.parametrize('leader_class', [Leader, TechLead])
def test_pass_leader(runner, leader_class):
    @click.group(cls=CliqueGroup, leader_class=leader_class)
    def group():
        pass

    @group.command()
    @pass_leader
    def promote(leader):
        assert isinstance(leader, leader_class)
        leader.send_message(leader.ctx.__class__.__name__)

    result = runner.invoke(group, ['promote'])
    assert result.exit_code == 0
    assert result.output == 'Context\n'
