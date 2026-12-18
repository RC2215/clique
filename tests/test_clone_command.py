import click
import pytest

from rc_clique import CliqueException, clone_command, pass_leader


def test_clone_command_overrides(runner):
    @click.command()
    @click.argument('task', type=click.Choice(['planning', 'testing']))
    @click.option('--days', type=int, prompt=True, callback=lambda _ctx, _param, value: value * 2)
    @click.option('--urgent', is_flag=True, hidden=True)
    def delegate(task, days, urgent):
        click.echo(f'Delegated {task} for {days} days. (Urgent: {urgent})')

    delegate_review = clone_command(delegate, 'delegate_review', {'task': 'review', 'days': 'three'})

    result = runner.invoke(delegate_review, ['--days', '5'])
    assert result.exit_code == 2
    assert 'No such option' in result.output

    result = runner.invoke(delegate_review, ['--help'])
    assert result.exit_code == 0
    assert 'TASK' not in result.output
    assert '--days' not in result.output

    result = runner.invoke(delegate_review, ['--urgent'])
    assert result.exit_code == 0
    assert result.output == 'Delegated review for three days. (Urgent: True)\n'

    result = runner.invoke(delegate_review, [])
    assert result.exit_code == 0
    assert result.output == 'Delegated review for three days. (Urgent: False)\n'

    delegate_planning = clone_command(delegate, 'delegate_planning', {'task': 'planning'})

    result = runner.invoke(delegate_planning, ['--days', '5'])
    assert result.exit_code == 0
    assert result.output == 'Delegated planning for 10 days. (Urgent: False)\n'

    result = runner.invoke(delegate_planning, ['--days', 'five'])
    assert result.exit_code == 2
    assert "Invalid value for '--days'" in result.output


def test_clone_of_clone(runner):
    @click.command()
    @click.option('--owner')
    @click.option('--deadline')
    def handover(owner, deadline):
        click.echo(f'Handed over to {owner} by {deadline}')

    pass_along = clone_command(handover, 'pass_along', {'owner': 'ops'})
    pass_it_on = clone_command(pass_along, 'pass_it_on', {'deadline': 'Friday'})

    result = runner.invoke(pass_it_on, [])
    assert result.exit_code == 0
    assert result.output == 'Handed over to ops by Friday\n'

    result = runner.invoke(pass_it_on, ['--help'])
    assert result.exit_code == 0
    assert '--owner' not in result.output
    assert '--deadline' not in result.output

    result = runner.invoke(pass_along, ['--deadline', 'Monday'])
    assert result.exit_code == 0
    assert result.output == 'Handed over to ops by Monday\n'


def test_base_command_unchanged(runner):
    @click.command(help='Plan the sprint')
    @click.argument('team')
    @click.option('--weeks', type=int, default=1)
    def plan(team, weeks):
        click.echo(f'Planned {weeks} weeks for {team}')

    params = list(plan.params)
    clone_command(plan, 'plan_quarter', {'weeks': 12}, help='Plan the quarter')

    assert plan.name == 'plan'
    assert plan.params == params
    assert plan.help == 'Plan the sprint'

    result = runner.invoke(plan, ['ops', '--weeks', '5'])
    assert result.exit_code == 0
    assert result.output == 'Planned 5 weeks for ops\n'


def test_command_class(runner):
    class CustomCommand(click.Command):
        pass

    @click.command(cls=CustomCommand)
    @click.option('--days', type=int)
    def estimate(days):
        click.echo(f'Estimated {days} days')

    guess = clone_command(estimate, 'guess', {'days': 5})

    assert type(guess) is CustomCommand
    result = runner.invoke(guess, [])
    assert result.exit_code == 0
    assert result.output == 'Estimated 5 days\n'


def test_name_normalization():
    @click.command()
    def command():
        pass

    clone = clone_command(command, 'My_Clone', {})
    assert clone.name == 'my-clone'


@pytest.mark.parametrize(
    'attr, value',
    [
        ('context_settings', {'help_option_names': ['-h']}),
        ('help', 'Review the pull request'),
        ('epilog', 'Approve with care'),
        ('short_help', 'Review it'),
        ('options_metavar', '[STYLING]'),
        ('add_help_option', False),
        ('no_args_is_help', True),
        ('hidden', True),
        ('deprecated', True),
    ],
)
def test_attributes_inherited(attr, value):
    review = click.Command('review', **{attr: value})
    lgtm = clone_command(review, 'lgtm', {})
    assert getattr(lgtm, attr) == value


def test_attributes_overridden(runner):
    @click.command(help='Revert the latest change', context_settings={'help_option_names': ['-h']})
    def revert():
        pass

    quick_fix = clone_command(revert, 'quick_fix', {}, help='Fix it', context_settings={'help_option_names': ['--how']})

    result = runner.invoke(quick_fix, ['--how'])
    assert result.exit_code == 0
    assert 'Fix it' in result.output
    assert 'Revert the latest change' not in result.output

    result = runner.invoke(quick_fix, ['-h'])
    assert result.exit_code == 2
    assert 'No such option' in result.output


def test_clone_command_with_pass_context_and_pass_leader(runner, group):
    @click.command()
    @click.option('--title')
    @click.pass_context
    @pass_leader
    def release(leader, ctx, title):
        leader.send_message(f'{ctx.info_name}: {title}')

    release_patch = clone_command(release, 'release_patch', {'title': 'patch'})
    group.add_command(release_patch)

    result = runner.invoke(group, ['release-patch'])
    assert result.exit_code == 0
    assert result.output == 'release-patch: patch\n'


def test_clone_command_with_no_callback(runner):
    placeholder = click.Command('placeholder', params=[click.Option(['--owner'])])
    placeholder_ops = clone_command(placeholder, 'placeholder_ops', {'owner': 'ops'})

    assert placeholder_ops.callback is None
    assert placeholder_ops.params == []

    result = runner.invoke(placeholder_ops, [])
    assert result.exit_code == 0
    assert result.output == ''


def test_clone_command_overrides_parameter_named_func(runner):
    @click.command()
    @click.option('--func')
    def automate(func):
        click.echo(f'Automated {func}')

    automate_reports = clone_command(automate, 'automate_reports', {'func': 'reports'})

    result = runner.invoke(automate_reports, [])
    assert result.exit_code == 0
    assert result.output == 'Automated reports\n'


def test_clone_group_is_not_supported():
    @click.group()
    def team():
        pass

    with pytest.raises(CliqueException, match='Groups are not supported'):
        clone_command(team, 'best_team', {})


def test_unknown_parameters():
    @click.command()
    @click.option('--timeout', type=int)
    @click.version_option('1.0')
    def release(timeout):
        click.echo(timeout)

    with pytest.raises(CliqueException, match=f'Unknown parameters for {release}: unknown, version'):
        clone_command(release, 'deliver', {'timeout': 30, 'version': True, 'unknown': 2})


@pytest.mark.parametrize('attr', ['params', 'callback', 'missing'])
def test_unknown_attributes(attr):
    @click.command()
    def release():
        pass

    with pytest.raises(CliqueException, match=f'Unknown attributes for {release}: {attr}'):
        clone_command(release, 'deliver', {}, **{attr: None})
