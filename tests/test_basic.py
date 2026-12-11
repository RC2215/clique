import click
import pytest

from rc_clique import CliqueException, CliqueGroup, Leader


# REVIEW: EpilogLeader, LoudLeader and the `report` fixture moved here from the middle of the file.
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


# REVIEW: removed test_group_commands: it overlapped this test (mapping keys are the names, the original name is not
#         reachable). Its extra check, that an exception in a command propagates, is Click's behaviour, not Clique's.
#         Added the "No such command" message check from it.
def test_commands_mapping(runner, report):
    group = CliqueGroup(commands={'summary': report, 'recap': report})

    for name in ('summary', 'recap'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 0
        assert result.output == 'All done\n'

    result = runner.invoke(group, ['report'])
    assert result.exit_code == 2
    assert "No such command 'report'." in result.output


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


# REVIEW: removed test_message_templates_per_group: duplicate of test_leader.py::test_send_message_templates_per_group.


def test_invoke_through_leader(runner, report):
    @click.group(cls=CliqueGroup, leader_class=LoudLeader)
    def group():
        click.echo('Group body')

    group.add_command(report)

    result = runner.invoke(group, ['report'])
    assert result.exit_code == 0, result.output
    assert result.output == 'Leading the way\nGroup body\nAll done\n'


# REVIEW: split from test_add_command (removed), which mixed name override, conflict and help_text.
#         This part: the command is registered under `name`, and its original name is not reachable.
def test_add_command_name(runner, group, report):
    group.add_command(report, name='digest')

    result = runner.invoke(group, ['digest'])
    assert result.exit_code == 0
    assert result.output == 'All done\n'

    result = runner.invoke(group, ['report'])
    assert result.exit_code == 2
    assert "No such command 'report'." in result.output


# REVIEW: split from test_add_command (removed): it registered the same command twice (`fail` as 'idle' and 'stop')
#         but never invoked the second name.
def test_add_command_twice(runner, group, report):
    group.add_command(report)
    group.add_command(report, name='digest')

    for name in ('report', 'digest'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 0
        assert result.output == 'All done\n'


# REVIEW: the conflict cases of test_add_command and test_command_aliases, gathered in one parametrized test.
#         The "nothing is registered" part stays in test_failed_add_command_registers_nothing.
@pytest.mark.parametrize(
    'name, aliases, conflict',
    [
        ('report', None, 'report'),  # name of an existing command
        ('rep', None, 'rep'),  # name equal to an existing alias
        ('digest', ['report'], 'report'),  # alias equal to an existing name
        ('digest', ['dig', 'rep'], 'rep'),  # alias of an existing command
    ],
)
def test_add_command_conflict(group, report, name, aliases, conflict):
    group.add_command(report, aliases=['rep'])

    with pytest.raises(CliqueException, match=f'A command named {conflict!r} already exists'):
        group.add_command(report, name=name, aliases=aliases)


# REVIEW: reduced to "every alias invokes the command". Conflicts moved to test_add_command_conflict;
#         `help_text=''` and the alias order in the list are covered by test_empty_help_text and
#         test_command_list_section.
def test_command_aliases(runner, group):
    @click.command()
    def status():
        click.echo('Still working on it...')

    group.add_command(status, aliases=['stat', 'st'])

    for name in ('status', 'stat', 'st'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 0
        assert result.output == 'Still working on it...\n'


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


def test_command_list_section(runner, group, report):
    group.add_command(report, aliases=['stat', 'st'])

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Commands:\n  report (st, stat)  Summarize the week\n' in result.output


# REVIEW: merged with test_hidden_command_sorted_first (removed). The hidden `archive` sorts before `report`, so the
#         exact `Commands:` section also covers a hidden command listed before a visible one.
def test_hidden_command(runner, group, report):
    @click.command(hidden=True)
    def archive():
        click.echo('Archived')

    group.add_command(archive, aliases=['arc'])
    group.add_command(report)

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Commands:\n  report  Summarize the week\n' in result.output
    assert 'arc' not in result.output

    for name in ('archive', 'arc'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 0
        assert result.output == 'Archived\n'


def test_only_hidden_commands(runner, group):
    @click.command(hidden=True)
    def secret():
        pass

    group.add_command(secret)

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Commands' not in result.output


# REVIEW: unchanged, but not in SPEC.md: add a spec item ("aliases are resolved in `resolve_command`, also with
#         `resilient_parsing`, e.g. for shell completion") or remove this test.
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
