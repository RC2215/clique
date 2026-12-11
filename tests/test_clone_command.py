import click
import pytest

from rc_clique import CliqueException, clone_command, pass_leader


@pytest.fixture(scope='function')
def base():
    @click.command(help='Base help', epilog='Base epilog', short_help='Base short')
    @click.argument('target')
    @click.option('--count', type=int, default=1)
    @click.option('--verbose', is_flag=True)
    def base(target, count, verbose):
        click.echo(f'target={target} count={count} verbose={verbose}')

    return base


def test_overrides_are_bound(runner, base):
    clone = clone_command(base, 'clone', {'count': 5})

    result = runner.invoke(clone, ['x', '--verbose'])
    assert result.exit_code == 0, result.output
    assert result.output == 'target=x count=5 verbose=True\n'


# REVIEW: added the `--help` check (spec: overridden parameters are removed from `--help` too).
def test_overridden_params_are_removed(runner, base):
    clone = clone_command(base, 'clone', {'count': 5, 'target': 'y'})

    assert [param.name for param in clone.params] == ['verbose']

    result = runner.invoke(clone, ['--count', '3'])
    assert result.exit_code == 2
    assert 'No such option' in result.output

    result = runner.invoke(clone, ['--help'])
    assert result.exit_code == 0
    assert '--count' not in result.output
    assert 'TARGET' not in result.output

    result = runner.invoke(clone, [])
    assert result.exit_code == 0, result.output
    assert result.output == 'target=y count=5 verbose=False\n'


# REVIEW: new, spec item "Parameter processing does not apply to overridden values": `type=int` does not convert '5'.
def test_overrides_skip_parameter_processing(runner):
    @click.command()
    @click.option('--count', type=int)
    def assign(count):
        click.echo(repr(count))

    result = runner.invoke(clone_command(assign, 'assign', {'count': '5'}), [])
    assert result.exit_code == 0, result.output
    assert result.output == "'5'\n"


def test_no_overrides(runner, base):
    clone = clone_command(base, 'clone', {})

    assert [param.name for param in clone.params] == [param.name for param in base.params]
    result = runner.invoke(clone, ['x', '--count', '2'])
    assert result.exit_code == 0, result.output
    assert result.output == 'target=x count=2 verbose=False\n'


# REVIEW: removed test_params_are_copied: it checks object identity (how the code works), not spec behaviour.
#         "cmd itself is unchanged" is covered by test_base_command_unchanged.


def test_base_command_unchanged(runner, base):
    params = list(base.params)
    clone_command(base, 'clone', {'count': 5}, help='Other help')

    assert base.name == 'base'
    assert base.params == params
    assert base.help == 'Base help'
    result = runner.invoke(base, ['x', '--count', '2'])
    assert result.exit_code == 0, result.output
    assert result.output == 'target=x count=2 verbose=False\n'


# REVIEW: parametrize names as one string, like the other test files (was a tuple).
@pytest.mark.parametrize(
    'name, expected',
    [('clone', 'clone'), ('my_clone', 'my-clone'), ('My_Big_Clone', 'my-big-clone'), ('a-b_c', 'a-b-c')],
)
def test_name_normalization(base, name, expected):
    assert clone_command(base, name, {}).name == expected


# REVIEW: replaces test_attributes_inherited (removed). It checked `hidden is False` and `deprecated is False`,
#         the defaults, so those checks could not fail, and it skipped context_settings, options_metavar,
#         add_help_option and no_args_is_help. Here every listed attribute has a value other than its default.
@pytest.mark.parametrize(
    'attr, value',
    [
        ('context_settings', {'help_option_names': ['-h']}),
        ('help', 'Base help'),
        ('epilog', 'Base epilog'),
        ('short_help', 'Base short'),
        ('options_metavar', '[OPTS]'),
        ('add_help_option', False),
        ('no_args_is_help', True),
        ('hidden', True),
        ('deprecated', True),
    ],
)
def test_attribute_carried_over(attr, value):
    cmd = click.Command('base', **{attr: value})
    assert getattr(clone_command(cmd, 'clone', {}), attr) == value


def test_attributes_overridden(runner, base):
    clone = clone_command(base, 'clone', {}, help='Clone help', hidden=True, epilog='Clone epilog')

    assert clone.help == 'Clone help'
    assert clone.hidden is True
    assert clone.epilog == 'Clone epilog'
    assert clone.short_help == 'Base short'

    result = runner.invoke(clone, ['--help'])
    assert result.exit_code == 0
    assert 'Clone help' in result.output
    assert 'Clone epilog' in result.output
    assert 'Base help' not in result.output


def test_context_settings_override(runner, base):
    clone = clone_command(base, 'clone', {}, context_settings={'help_option_names': ['-h', '--help']})

    result = runner.invoke(clone, ['-h'])
    assert result.exit_code == 0
    assert 'Base help' in result.output


def test_group_rejected():
    @click.group()
    def grp():
        pass

    with pytest.raises(CliqueException, match='Groups are not supported'):
        clone_command(grp, 'clone', {})


# REVIEW: one regex `match` instead of splitting the message on ':'; it also checks that only 'missing' is listed.
def test_unknown_parameter(base):
    with pytest.raises(CliqueException, match=r'Unknown parameters for .*: missing$'):
        clone_command(base, 'clone', {'count': 1, 'missing': 2})


# REVIEW: one regex `match` instead of a second assert on `exc_info`.
@pytest.mark.parametrize('attr', ['params', 'callback', 'bogus'])
def test_unknown_attribute(base, attr):
    with pytest.raises(CliqueException, match=f'Unknown attributes for .*: {attr}$'):
        clone_command(base, 'clone', {}, **{attr: None})


def test_command_class_preserved(runner):
    class CustomCommand(click.Command):
        pass

    @click.command(cls=CustomCommand)
    @click.option('--value')
    def custom(value):
        click.echo(value)

    clone = clone_command(custom, 'clone', {'value': 'v'})

    assert type(clone) is CustomCommand
    result = runner.invoke(clone, [])
    assert result.exit_code == 0, result.output
    assert result.output == 'v\n'


def test_no_callback():
    cmd = click.Command('nothing', params=[click.Option(['--value'])])
    clone = clone_command(cmd, 'clone', {'value': 1})

    assert clone.callback is None
    assert clone.params == []


# REVIEW: removed test_callback_metadata_preserved: `callback.__name__` is not in the spec. Add a spec item if it
#         matters to users, and restore the test.


# REVIEW: new, spec item "Works with `@click.pass_context` and `@pass_leader` callbacks" (both decorators, one test).
def test_clone_with_pass_context_and_pass_leader(runner, group):
    @click.command()
    @click.option('--title')
    @click.pass_context
    @pass_leader
    def promote(leader, ctx, title):
        leader.send_message(f'{ctx.info_name}: {title}')

    group.add_command(clone_command(promote, 'promote_lead', {'title': 'lead'}))

    result = runner.invoke(group, ['promote-lead'])
    assert result.exit_code == 0, result.output
    assert result.output == 'promote-lead: lead\n'


# REVIEW: trimmed to the group integration: the clone is listed and invoked under its normalized name.
#         Removed the invocation of `base`, already covered by test_base_command_unchanged.
def test_clone_in_group(runner, group, base):
    group.add_command(base)
    group.add_command(clone_command(base, 'triple_base', {'count': 3}))

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'triple-base' in result.output

    result = runner.invoke(group, ['triple-base', 'x'])
    assert result.exit_code == 0, result.output
    assert result.output == 'target=x count=3 verbose=False\n'
