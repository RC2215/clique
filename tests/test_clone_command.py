import click
import pytest

from rc_clique import CliqueException, clone_command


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


def test_overridden_params_are_removed(runner, base):
    clone = clone_command(base, 'clone', {'count': 5, 'target': 'y'})

    assert [param.name for param in clone.params] == ['verbose']

    result = runner.invoke(clone, ['--count', '3'])
    assert result.exit_code == 2
    assert 'No such option' in result.output

    result = runner.invoke(clone, [])
    assert result.exit_code == 0, result.output
    assert result.output == 'target=y count=5 verbose=False\n'


def test_no_overrides(runner, base):
    clone = clone_command(base, 'clone', {})

    assert [param.name for param in clone.params] == [param.name for param in base.params]
    result = runner.invoke(clone, ['x', '--count', '2'])
    assert result.exit_code == 0, result.output
    assert result.output == 'target=x count=2 verbose=False\n'


def test_params_are_copied(base):
    clone = clone_command(base, 'clone', {})

    for original, copied in zip(base.params, clone.params, strict=True):
        assert original is not copied


def test_base_command_unchanged(runner, base):
    params = list(base.params)
    clone_command(base, 'clone', {'count': 5}, help='Other help')

    assert base.name == 'base'
    assert base.params == params
    assert base.help == 'Base help'
    result = runner.invoke(base, ['x', '--count', '2'])
    assert result.exit_code == 0, result.output
    assert result.output == 'target=x count=2 verbose=False\n'


@pytest.mark.parametrize(
    ('name', 'expected'),
    [('clone', 'clone'), ('my_clone', 'my-clone'), ('My_Big_Clone', 'my-big-clone'), ('a-b_c', 'a-b-c')],
)
def test_name_normalization(base, name, expected):
    assert clone_command(base, name, {}).name == expected


def test_attributes_inherited(base):
    clone = clone_command(base, 'clone', {})

    assert clone.help == 'Base help'
    assert clone.epilog == 'Base epilog'
    assert clone.short_help == 'Base short'
    assert clone.hidden is False
    assert clone.deprecated is False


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


def test_unknown_parameter(base):
    with pytest.raises(CliqueException, match='Unknown parameters') as exc_info:
        clone_command(base, 'clone', {'count': 1, 'missing': 2})
    assert 'missing' in str(exc_info.value)
    assert 'count' not in str(exc_info.value).split(':', 1)[1]


@pytest.mark.parametrize('attr', ['params', 'callback', 'bogus'])
def test_unknown_attribute(base, attr):
    with pytest.raises(CliqueException, match='Unknown attributes') as exc_info:
        clone_command(base, 'clone', {}, **{attr: None})
    assert attr in str(exc_info.value)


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


def test_callback_metadata_preserved(base):
    clone = clone_command(base, 'clone', {'count': 5})

    assert clone.callback is not None
    assert clone.callback.__name__ == base.callback.__name__


def test_clone_in_group(runner, group, base):
    group.add_command(base)
    group.add_command(clone_command(base, 'triple_base', {'count': 3}))

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert 'base' in result.output
    assert 'triple-base' in result.output

    result = runner.invoke(group, ['triple-base', 'x'])
    assert result.exit_code == 0, result.output
    assert result.output == 'target=x count=3 verbose=False\n'

    result = runner.invoke(group, ['base', 'x'])
    assert result.exit_code == 0, result.output
    assert result.output == 'target=x count=1 verbose=False\n'
