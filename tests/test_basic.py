import click
import pytest

from rc_clique import CliqueException, CliqueGroup, Leader, pass_leader


def test_group_commands(runner):
    @click.command()
    def defer():
        """
        Reschedule important things for a later time
        """
        raise NotImplementedError()

    group = CliqueGroup(commands={'cancel': defer})

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'defer' not in result.output
    assert 'cancel' in result.output
    assert 'Reschedule important things for a later time' in result.output

    result = runner.invoke(group, ['defer'])
    assert result.exit_code == 2
    assert "No such command 'defer'." in result.output

    result = runner.invoke(group, ['cancel'])
    assert result.exit_code == 1
    assert isinstance(result.exception, NotImplementedError)


def test_add_command(runner):
    failure_name, success_name, non_existent_name = 'idle', 'do', 'complete'

    @click.command(name=failure_name)
    def fail():
        pass

    @click.command(name=non_existent_name)
    def succeed():
        pass

    group = CliqueGroup(commands=[fail])
    with pytest.raises(CliqueException, match=f'A command named {failure_name!r} already exists'):
        group.add_command(fail)
    group.add_command(fail, name='stop')
    group.add_command(succeed, name=success_name, help_text='Just do')

    result = runner.invoke(group, ['--help'])
    assert 'Just do\n' in result.output

    result = runner.invoke(group, [success_name])
    assert result.exit_code == 0

    result = runner.invoke(group, [non_existent_name])
    assert result.exit_code == 2


def test_command_aliases(runner, group):
    @click.command()
    def status():
        """
        Report the project status
        """
        click.echo('Still working on it...')

    group.add_command(status, aliases=['stat', 'st'], help_text='')
    with pytest.raises(CliqueException, match=f'A command named {"status"!r} already exists'):
        group.add_command(status, name='poll', aliases=['status'])
    with pytest.raises(CliqueException, match=f'A command named {"st"!r} already exists'):
        group.add_command(status, name='st')

    for name in ('status', 'stat', 'st'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 0
        assert result.output == 'Still working on it...\n'

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'status (st, stat)\n' in result.output
    assert 'Report the project status' not in result.output


class EpilogLeader(Leader):
    @property
    def attrs(self):
        return {'epilog': 'Led by example'}


class LoudLeader(Leader):
    def invoke(self, group_invoke, *args, **kwargs):
        def checked_invoke(ctx):
            assert ctx is click.get_current_context()
            click.echo('Leading the way')
            return group_invoke(ctx)

        return super().invoke(checked_invoke, *args, **kwargs)


@pytest.fixture(scope='function')
def report():
    @click.command()
    def report():
        """
        Summarize the week
        """
        click.echo('All done')

    return report


def test_commands_mapping(runner, report):
    group = CliqueGroup(commands={'summary': report, 'recap': report})

    for name in ('summary', 'recap'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 0
        assert result.output == 'All done\n'

    result = runner.invoke(group, ['report'])
    assert result.exit_code == 2


def test_commands_sequence(runner, report):
    @click.command()
    def plan():
        click.echo('Planned')

    group = CliqueGroup(commands=[report, plan])

    result = runner.invoke(group, ['report'])
    assert result.exit_code == 0
    assert result.output == 'All done\n'

    result = runner.invoke(group, ['plan'])
    assert result.exit_code == 0
    assert result.output == 'Planned\n'


def test_commands_sequence_conflicting_names(report):
    @click.command(name='report')
    def other():
        pass

    with pytest.raises(CliqueException, match='Conflicting names detected in the provided commands'):
        CliqueGroup(commands=[report, other])


def test_leader_attrs_passed_to_group(runner):
    group = CliqueGroup(name='team', leader_class=EpilogLeader)
    assert group.epilog == 'Led by example'

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Led by example' in result.output


def test_message_templates_per_group(runner):
    @click.command()
    @pass_leader
    def greet(leader):
        leader.send_message(key='hello', values={'name': 'team'})

    first = CliqueGroup(commands=[greet], message_templates={'hello': 'Hi $name'})
    second = CliqueGroup(commands=[greet], message_templates={'hello': 'Good morning, $name'})

    result = runner.invoke(first, ['greet'])
    assert result.exit_code == 0
    assert result.output == 'Hi team\n'

    result = runner.invoke(second, ['greet'])
    assert result.exit_code == 0
    assert result.output == 'Good morning, team\n'


def test_invoke_through_leader(runner, report):
    @click.group(cls=CliqueGroup, leader_class=LoudLeader)
    def group():
        click.echo('Group body')

    group.add_command(report)

    result = runner.invoke(group, ['report'])
    assert result.exit_code == 0, result.output
    assert result.output == 'Leading the way\nGroup body\nAll done\n'


def test_failed_add_command_registers_nothing(runner, group, report):
    group.add_command(report, aliases=['rep'])

    with pytest.raises(CliqueException, match=f'A command named {"rep"!r} already exists'):
        group.add_command(report, name='digest', aliases=['dig', 'rep'])

    for name in ('digest', 'dig'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 2
        assert f"No such command '{name}'." in result.output

    result = runner.invoke(group, ['--help'])
    assert 'digest' not in result.output


def test_help_text_only_in_group_list(runner, group, report):
    group.add_command(report, help_text='Weekly summary')

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Weekly summary' in result.output
    assert 'Summarize the week' not in result.output

    result = runner.invoke(group, ['report', '--help'])
    assert result.exit_code == 0
    assert 'Summarize the week' in result.output
    assert 'Weekly summary' not in result.output


def test_empty_help_text(runner, group, report):
    group.add_command(report, help_text='')

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Summarize the week' not in result.output
    assert '  report\n' in result.output


def test_hidden_command(runner, group, report):
    @click.command(hidden=True)
    def secret():
        click.echo('Classified')

    group.add_command(report)
    group.add_command(secret, aliases=['sec'])

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'report' in result.output
    assert 'secret' not in result.output
    assert 'sec' not in result.output

    for name in ('secret', 'sec'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 0
        assert result.output == 'Classified\n'


def test_only_hidden_commands(runner, group):
    @click.command(hidden=True)
    def secret():
        pass

    group.add_command(secret)

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Commands' not in result.output


@pytest.mark.parametrize(
    'args, expected_name, found',
    [
        (['status'], 'status', True),
        (['st'], 'status', True),
        (['unknown'], None, False),
    ],
)
def test_resolve_command_resilient_parsing(group, args, expected_name, found):
    @click.command()
    def status():
        pass

    group.add_command(status, aliases=['st'])

    ctx = group.make_context('group', list(args), resilient_parsing=True)
    cmd_name, cmd, remaining = group.resolve_command(ctx, list(args))
    assert cmd_name == expected_name
    assert (cmd is status) is found
    assert remaining == []


def test_command_list_section(runner, group, report):
    group.add_command(report, aliases=['stat', 'st'])

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Commands:\n  report (st, stat)  Summarize the week\n' in result.output


def test_hidden_command_sorted_first(runner, group, report):
    @click.command(hidden=True)
    def archive():
        pass

    group.add_command(archive)
    group.add_command(report)

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'archive' not in result.output
    assert 'Commands:\n  report  Summarize the week\n' in result.output
