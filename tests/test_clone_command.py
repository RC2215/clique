import click
import pytest

from rc_clique import CliqueException, clone_command, pass_leader


def test_overrides_replace_parameters(runner):
    @click.command()
    @click.argument('task', type=click.Choice(['planning', 'testing']))
    @click.option('--days', type=int, prompt=True, callback=lambda _ctx, _param, value: value * 2)
    def delegate(task, days):
        click.echo(f'Delegated {task} for {days} days')

    delegate_review = clone_command(delegate, 'delegate_review', {'task': 'review', 'days': 'three'})

    result = runner.invoke(delegate_review, ['--days', '5'])
    assert result.exit_code == 2
    assert 'No such option' in result.output

    result = runner.invoke(delegate_review, ['--help'])
    assert result.exit_code == 0
    assert 'TASK' not in result.output
    assert '--days' not in result.output

    result = runner.invoke(delegate_review, [])
    assert result.exit_code == 0
    assert result.output == 'Delegated review for three days\n'


def test_kept_params_keep_processing(runner):
    @click.command()
    @click.argument('task')
    @click.option('--count', type=int, default=1)
    @click.option('--urgent', is_flag=True, hidden=True)
    @click.option('--team')
    def assign(task, count, urgent, team):
        click.echo(f'{task!r} {count!r} {urgent!r} {team!r}')

    assign_ops = clone_command(assign, 'assign_ops', {'team': 'ops'})

    result = runner.invoke(assign_ops, ['cleanup', '--count', '2', '--urgent'])
    assert result.exit_code == 0
    assert result.output == "'cleanup' 2 True 'ops'\n"

    result = runner.invoke(assign_ops, ['cleanup'])
    assert result.exit_code == 0
    assert result.output == "'cleanup' 1 False 'ops'\n"

    result = runner.invoke(assign_ops, ['cleanup', '--count', 'two'])
    assert result.exit_code == 2
    assert "'two' is not a valid integer" in result.output

    result = runner.invoke(assign_ops, ['--help'])
    assert result.exit_code == 0
    assert 'TASK' in result.output
    assert '--count' in result.output
    assert '--urgent' not in result.output
    assert '--team' not in result.output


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
    result = runner.invoke(plan, ['ops', '--weeks', '2'])
    assert result.exit_code == 0
    assert result.output == 'Planned 2 weeks for ops\n'


def test_command_class_preserved(runner):
    class CustomCommand(click.Command):
        pass

    @click.command(cls=CustomCommand)
    @click.option('--days', type=int)
    def estimate(days):
        click.echo(f'Estimated {days} days')

    guess = clone_command(estimate, 'guess', {'days': 7})

    assert type(guess) is CustomCommand
    result = runner.invoke(guess, [])
    assert result.exit_code == 0
    assert result.output == 'Estimated 7 days\n'


@pytest.mark.parametrize(
    'name, expected',
    [('clone', 'clone'), ('My_Big_Clone', 'my-big-clone')],
)
def test_name_normalization(name, expected):
    @click.command()
    def command():
        pass

    clone = clone_command(command, name, {})
    assert clone.name == expected


@pytest.mark.parametrize(
    'attr, value',
    [
        ('context_settings', {'help_option_names': ['-h']}),
        ('help', 'Review the pull request'),
        ('epilog', 'Approve with care'),
        ('short_help', 'Review it'),
        ('options_metavar', '[FLAGS]'),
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

    quick_fix = clone_command(revert, 'quick_fix', {}, help='Fix it', context_settings={'help_option_names': ['--sos']})

    result = runner.invoke(quick_fix, ['--sos'])
    assert result.exit_code == 0
    assert 'Fix it' in result.output
    assert 'Revert the latest change' not in result.output

    result = runner.invoke(quick_fix, ['-h'])
    assert result.exit_code == 2
    assert 'No such option' in result.output


def test_clone_with_pass_context_and_pass_leader(runner, group):
    @click.command()
    @click.option('--title')
    @click.pass_context
    @pass_leader
    def promote(leader, ctx, title):
        leader.send_message(f'{ctx.info_name}: {title}')

    promote_lead = clone_command(promote, 'promote_lead', {'title': 'lead'})
    group.add_command(promote_lead)

    result = runner.invoke(group, ['promote-lead'])
    assert result.exit_code == 0
    assert result.output == 'promote-lead: lead\n'


def test_clone_command_with_no_callback(runner):
    placeholder = click.Command('placeholder', params=[click.Option(['--owner'])])
    placeholder_ops = clone_command(placeholder, 'placeholder_ops', {'owner': 'ops'})

    assert placeholder_ops.callback is None
    assert placeholder_ops.params == []

    result = runner.invoke(placeholder_ops, [])
    assert result.exit_code == 0
    assert result.output == ''


def test_clone_group_is_not_supported():
    @click.group()
    def team():
        pass

    with pytest.raises(CliqueException, match='Groups are not supported'):
        clone_command(team, 'best_team', {})


def test_unknown_parameter():
    @click.command()
    @click.option('--timeout', type=int)
    def configure(timeout):
        click.echo(timeout)

    with pytest.raises(CliqueException, match=f'Unknown parameters for {configure}: extra, unknown'):
        clone_command(configure, 'reconfigure', {'timeout': 30, 'unknown': 2, 'extra': 3})


@pytest.mark.parametrize('attr', ['params', 'callback', 'missing'])
def test_unknown_attribute(attr):
    @click.command()
    def configure():
        pass

    with pytest.raises(CliqueException, match=f'Unknown attributes for {configure}: {attr}'):
        clone_command(configure, 'reconfigure', {}, **{attr: None})
