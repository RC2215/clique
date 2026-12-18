import click
import pytest

from rc_clique import CliqueException, CliqueGroup, Leader, pass_leader


class CustomGroup(CliqueGroup):
    pass


class NewLeader(Leader):
    @property
    def attrs(self):
        return {'epilog': 'You are the team'}

    def invoke(self, group_invoke, *args, **kwargs):
        click.echo('I am the leader')
        return super().invoke(group_invoke, *args, **kwargs)


class Administrator:
    pass


@pytest.mark.parametrize('invalid_leader_class', [Administrator, Leader(), 'Leader', None])
def test_invalid_leader_class(invalid_leader_class):
    with pytest.raises(CliqueException, match=f'must be a subclass of {Leader}'):

        @click.group(cls=CliqueGroup, leader_class=invalid_leader_class)
        def group():
            pass


def test_leader_attrs_passed_to_group(runner):
    group = CliqueGroup(name='team', leader_class=NewLeader)

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'You are the team' in result.output


def test_leader_attrs_conflict():
    with pytest.raises(CliqueException, match='Conflicting attributes with NewLeader: epilog'):
        CliqueGroup(name='team', leader_class=NewLeader, epilog='We are a team')


def test_group_invoke_via_leader(runner):
    @click.command()
    def recognize():
        click.echo('Well done!')

    @click.group(cls=CliqueGroup, leader_class=NewLeader)
    def group():
        click.echo('Teamwork')

    group.add_command(recognize)

    result = runner.invoke(group, ['recognize'])
    assert result.exit_code == 0
    assert result.output == 'I am the leader\nTeamwork\nWell done!\n'


def test_group_invoke_given_context(capsys):
    @click.group(cls=CliqueGroup)
    @click.option('--team')
    def group(team):
        click.echo(f'Team: {team}')

    @group.command()
    @pass_leader
    def approve(leader):
        leader.send_message('Approved')

    ctx = group.make_context('group', ['--team', 'ops', 'approve'])
    group.invoke(ctx)
    assert capsys.readouterr().out == 'Team: ops\nApproved\n'

    ctx = group.make_context('group', ['--team', 'ops', 'approve'])
    other_ctx = group.make_context('group', ['--team', 'qa', 'approve'])
    with other_ctx:
        group.invoke(ctx)
    assert capsys.readouterr().out == 'Team: ops\nApproved\n'


def test_commands_mapping(runner):
    @click.command()
    def defer():
        """
        Reschedule important things for a later time
        """
        raise NotImplementedError()

    group = CliqueGroup(commands={'cancel': defer, 'drop': defer})

    for name in ('cancel', 'drop'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 1
        assert isinstance(result.exception, NotImplementedError)

    result = runner.invoke(group, ['defer'])
    assert result.exit_code == 2
    assert "No such command 'defer'." in result.output

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert (
        'Commands:\n'
        '  cancel  Reschedule important things for a later time\n'
        '  drop    Reschedule important things for a later time\n'
    ) in result.output
    assert 'defer' not in result.output


def test_commands_sequence(runner):
    @click.command()
    def plan():
        click.echo('Planned')

    @click.command()
    def implement():
        click.echo('Re-planned')

    group = CliqueGroup(commands=[plan, implement])

    result = runner.invoke(group, ['plan'])
    assert result.exit_code == 0
    assert result.output == 'Planned\n'

    result = runner.invoke(group, ['implement'])
    assert result.exit_code == 0
    assert result.output == 'Re-planned\n'


def test_commands_sequence_conflicting_names():
    @click.command(name='work')
    def meet():
        pass

    @click.command()
    def work():
        pass

    with pytest.raises(CliqueException, match='Conflicting names detected in the provided commands'):
        CliqueGroup(commands=[work, meet])


def test_add_command_name(runner, group):
    @click.command()
    def complete():
        click.echo('Done')

    group.add_command(complete, name='do', help_text='Just do')

    result = runner.invoke(group, ['do'])
    assert result.exit_code == 0
    assert result.output == 'Done\n'

    result = runner.invoke(group, ['complete'])
    assert result.exit_code == 2
    assert "No such command 'complete'." in result.output

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert '  do  Just do\n' in result.output


def test_add_command_twice(runner, group):
    @click.command()
    def idle():
        click.echo('Waiting for input')

    group.add_command(idle)
    group.add_command(idle, name='stop')

    for name in ('idle', 'stop'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 0
        assert result.output == 'Waiting for input\n'


@pytest.mark.parametrize('name', ['status', 'poll'])
def test_command_aliases(runner, group, name):
    @click.command()
    @click.argument('task')
    @click.option('--days', type=int)
    def status(task, days):
        click.echo(f'Still working on {task}, {days} more days...')

    group.add_command(status, name=name, aliases=['stat', 'st'])

    for cmd_name in (name, 'stat', 'st'):
        result = runner.invoke(group, [cmd_name, 'cleanup', '--days', '2'])
        assert result.exit_code == 0
        assert result.output == 'Still working on cleanup, 2 more days...\n'


def test_alias_help_shows_command_name(runner, group):
    @click.command()
    def status():
        pass

    group.add_command(status, aliases=['st'])

    result = runner.invoke(group, ['st', '--help'])
    assert result.exit_code == 0
    assert 'Usage: group status' in result.output


@pytest.mark.parametrize(
    'name, aliases, conflict',
    [
        ('existing_name', None, 'existing_name'),
        ('existing_alias', None, 'existing_alias'),
        ('new_name', ['existing_name'], 'existing_name'),
        ('new_name', ['new_alias', 'existing_alias'], 'existing_alias'),
    ],
)
def test_add_command_conflict(group, name, aliases, conflict):
    @click.command(name='existing_name')
    def command():
        pass

    group.add_command(command, aliases=['existing_alias'])

    with pytest.raises(CliqueException, match=f'A command named {conflict!r} already exists'):
        group.add_command(command, name=name, aliases=aliases)


def test_add_command_conflict_with_constructor_command():
    @click.command()
    def idle():
        pass

    group = CliqueGroup(commands=[idle])

    with pytest.raises(CliqueException, match=f'A command named {"idle"!r} already exists'):
        group.add_command(idle)


def test_failed_add_command_registers_nothing(runner, group):
    @click.command(name='existing_name')
    def command():
        pass

    group.add_command(command, aliases=['existing_alias'])

    with pytest.raises(CliqueException, match=f'A command named {"existing_alias"!r} already exists'):
        group.add_command(command, name='new_name', aliases=['new_alias', 'existing_alias'])

    for name in ('new_name', 'new_alias'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 2
        assert f"No such command '{name}'." in result.output

    group.add_command(command, name='new_name', aliases=['new_alias'])


def test_help_text_per_group(runner):
    @click.command()
    def status():
        """
        Report the project status
        """

    @click.group(cls=CliqueGroup)
    def managers():
        pass

    @click.group(cls=CliqueGroup)
    def developers():
        pass

    managers_text, developers_text = 'Everything is on track', 'Everything is going wrong'
    managers.add_command(status, help_text=managers_text)
    developers.add_command(status, help_text=developers_text)

    for team, help_text in ((managers, managers_text), (developers, developers_text)):
        result = runner.invoke(team, ['--help'])
        assert result.exit_code == 0
        assert f'Commands:\n  status  {help_text}\n' in result.output

        result = runner.invoke(team, ['status', '--help'])
        assert result.exit_code == 0
        assert 'Report the project status' in result.output
        assert help_text not in result.output


def test_empty_help_text(runner, group):
    @click.command()
    def status():
        """
        Report the project status
        """

    group.add_command(status, help_text='')

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Report the project status' not in result.output
    assert '  status\n' in result.output


def test_command_list_section(runner, group):
    @click.command()
    def status():
        """
        Report the project status
        """

    group.add_command(status, aliases=['stat', 'st'])
    group.add_command(status, name='poll', aliases=['pl', 'p'], help_text='Ask the team for an update')

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert '  status (st, stat)  Report the project status\n' in result.output
    assert '  poll (p, pl)       Ask the team for an update\n' in result.output


def test_hidden_command(runner, group):
    @click.command()
    def deploy():
        pass

    @click.command(hidden=True)
    def archive():
        click.echo('Archived')

    group.add_command(archive, aliases=['arc'])

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Commands' not in result.output

    group.add_command(deploy)

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'Commands:\n  deploy\n' in result.output
    assert 'arc' not in result.output

    for name in ('archive', 'arc'):
        result = runner.invoke(group, [name])
        assert result.exit_code == 0
        assert result.output == 'Archived\n'


def test_subgroup_class(group):
    @group.group()
    def team():
        pass

    custom_group = CustomGroup('custom_group')

    @custom_group.group()
    def department():
        pass

    assert type(team) is CliqueGroup
    assert type(department) is CustomGroup
