import contextlib

import click
import pytest

from rc_clique import CliqueException, CliqueGroup, Leader, LeaderException, pass_leader, progress_generator


class TechLead(Leader):
    pass


class Administrator:
    pass


# REVIEW: replaces RecordingLead and the `recording_lead` fixture. They patched the private `_progressbar_factory`
#         and kept the bars in a class attribute shared between tests. Leader reads `progressbar_factory`
#         when it is created, so patching the module name is enough, and monkeypatch undoes it after the test.
@pytest.fixture(scope='function')
def progressbars(monkeypatch):
    """Arguments of every progress bar created; build the group after this fixture, with `make_group()`."""
    bars = []

    def factory(**kwargs):
        bars.append(kwargs)
        return click.progressbar(**kwargs)

    monkeypatch.setattr('rc_clique.leader.progressbar_factory', factory)
    return bars


# REVIEW: removed the local `make_group` helper: the tests use the `make_group` fixture from conftest.py.


@pytest.mark.parametrize('invalid_leader_class', [Administrator, Leader(), 'Leader', None])
def test_invalid_leader_class(invalid_leader_class):
    with pytest.raises(CliqueException, match=f'must be a subclass of {Leader}'):

        @click.group(cls=CliqueGroup, leader_class=invalid_leader_class)
        def group():
            pass


# --- pass_leader ---


# REVIEW: asserts the Leader's exact type instead of echoing `leader.ctx.__class__.__name__`
#         (`ctx` is covered by test_ctx_inside_command), and adds the spec item "Click parameters follow".
@pytest.mark.parametrize('leader_class', [Leader, TechLead])
def test_pass_leader(runner, make_group, leader_class):
    group = make_group(leader_class=leader_class)

    @group.command()
    @click.option('--title', default='lead')
    @pass_leader
    def promote(leader, title):
        assert type(leader) is leader_class
        leader.send_message(f'Promoted to {title}')

    result = runner.invoke(group, ['promote', '--title', 'manager'])
    assert result.exit_code == 0, result.output
    assert result.output == 'Promoted to manager\n'


# REVIEW: new, spec item "In nested groups, the innermost CliqueGroup's Leader is used".
def test_pass_leader_innermost_group(runner):
    @click.group(cls=CliqueGroup, message_templates={'who': 'Company'})
    def company():
        pass

    @company.group(cls=CliqueGroup, message_templates={'who': 'Team'})
    def team():
        pass

    @team.command()
    @pass_leader
    def promote(leader):
        leader.send_message(key='who')

    result = runner.invoke(company, ['team', 'promote'])
    assert result.exit_code == 0, result.output
    assert result.output == 'Team\n'


# REVIEW: the pass_leader error tests moved up from the end of the file, next to the other pass_leader tests.
def test_pass_leader_without_context():
    @pass_leader
    def promote(leader):
        pass

    with pytest.raises(CliqueException, match='No Leader object found'):
        promote()


def test_pass_leader_without_clique_group(runner):
    @click.group()
    def group():
        pass

    @group.command()
    @pass_leader
    def promote(leader):
        pass

    result = runner.invoke(group, ['promote'])
    assert result.exit_code == 1
    assert 'Error: No Leader object found' in result.output


# --- ctx / attrs / invoke ---


def test_ctx_outside_context():
    assert Leader().ctx is None


def test_attrs_default():
    assert Leader().attrs == {}


def test_ctx_inside_command(runner, group):
    @group.command()
    @click.pass_context
    @pass_leader
    def onboard(leader, ctx):
        assert leader.ctx is ctx

    result = runner.invoke(group, ['onboard'])
    assert result.exit_code == 0, result.output


def test_invoke_without_context():
    with pytest.raises(LeaderException, match='No active Context found for group invocation'):
        Leader().invoke(lambda ctx: None)


def test_invoke_passes_active_context():
    calls = []
    ctx = click.Context(click.Command('standup'))
    with ctx:
        assert Leader().invoke(lambda c: calls.append(c) or 'done') == 'done'
    assert calls == [ctx]


# --- send_message ---


@pytest.mark.parametrize(
    'kwargs, expected',
    [
        ({'text': 'Meeting at noon'}, 'Meeting at noon\n'),
        ({'key': 'greet', 'values': {'name': 'Dana'}}, 'Hello Dana!\n'),
        ({'key': 'greet'}, 'Hello $name!\n'),
        ({'key': 'greet', 'values': {'other': 'x'}}, 'Hello $name!\n'),
        ({'key': 'unknown'}, ''),
        ({'key': 'empty'}, ''),
        ({'text': ''}, ''),
        ({}, ''),
    ],
)
def test_send_message(runner, make_group, kwargs, expected):
    group = make_group(message_templates={'greet': 'Hello $name!', 'empty': ''})

    @group.command()
    @pass_leader
    def announce(leader):
        leader.send_message(**kwargs)

    result = runner.invoke(group, ['announce'])
    assert result.exit_code == 0, result.output
    assert result.output == expected


# REVIEW: removed test_send_message_key_without_templates: covered by the `{'key': 'unknown'}` case above.


def test_send_message_text_and_key(runner, make_group):
    group = make_group(message_templates={'greet': 'Hello'})

    @group.command()
    @pass_leader
    def announce(leader):
        leader.send_message('Hi', key='greet')

    result = runner.invoke(group, ['announce'])
    assert result.exit_code == 1
    assert 'Error: Cannot mix raw text and template key' in result.output


# REVIEW: merged test_send_message_err and test_send_message_no_newline (removed): one spec item,
#         "kwargs are passed to click.secho". test_send_message_color stays separate: it needs `color=True`,
#         and with it `secho` adds a reset code to unstyled text too.
@pytest.mark.parametrize(
    'kwargs, stdout, stderr',
    [
        ({'err': True}, '', 'Escalated\n'),
        ({'nl': False}, 'Escalated', ''),
    ],
)
def test_send_message_kwargs(runner, group, kwargs, stdout, stderr):
    @group.command()
    @pass_leader
    def escalate(leader):
        leader.send_message('Escalated', **kwargs)

    result = runner.invoke(group, ['escalate'])
    assert result.exit_code == 0, result.output
    assert result.stdout == stdout
    assert result.stderr == stderr


def test_send_message_color(runner, group):
    @group.command()
    @pass_leader
    def alert(leader):
        leader.send_message('urgent', fg='red')

    result = runner.invoke(group, ['alert'], color=True)
    assert result.output == click.style('urgent', fg='red') + '\n'


def test_send_message_templates_per_group(runner, make_group):
    sales = make_group(message_templates={'status': 'Sales on track'})
    support = make_group(message_templates={'status': 'Support on track'})

    @click.command()
    @pass_leader
    def report(leader):
        leader.send_message(key='status')

    sales.add_command(report)
    support.add_command(report)

    assert runner.invoke(sales, ['report']).output == 'Sales on track\n'
    assert runner.invoke(support, ['report']).output == 'Support on track\n'


# --- progress_notification ---


def test_progress_notification_outside_context():
    with pytest.raises(LeaderException, match='No active Context found for progress notification'):
        with Leader().progress_notification('audit'):
            pass


def test_progress_notification_shows_bar(runner, make_group, progressbars):
    group = make_group()

    @group.command()
    @pass_leader
    def audit(leader):
        with leader.progress_notification('audit'):
            items = list(progress_generator(['q1', 'q2', 'q3'], 'audit'))
        leader.send_message(','.join(items))

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 0, result.output
    assert result.output == 'audit\nq1,q2,q3\n'
    assert progressbars == [{'label': 'audit', 'length': 3}]


# REVIEW: split from test_progress_notification_ignores_other_generators (removed), which branched on `inside`.
def test_progress_notification_ignores_other_labels(runner, make_group, progressbars):
    group = make_group()

    @group.command()
    @pass_leader
    def audit(leader):
        with leader.progress_notification('audit'):
            list(progress_generator(['q1', 'q2'], 'payroll'))

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 0, result.output
    assert result.output == ''
    assert progressbars == []


# REVIEW: the other half of the split test above.
def test_progress_notification_ignores_generators_outside(runner, make_group, progressbars):
    group = make_group()

    @group.command()
    @pass_leader
    def audit(leader):
        with leader.progress_notification('audit'):
            pass
        list(progress_generator(['q1', 'q2'], 'audit'))

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 0, result.output
    assert result.output == ''
    assert progressbars == []


def finish(tasks):
    list(tasks)


def fail(tasks):
    for _ in tasks:
        raise ValueError('missing receipt')


def stop(tasks):
    for _ in tasks:
        break


# REVIEW: simplified: each way of leaving the block is a function (`finish`, `fail`, `stop`) instead of
#         `if exit_mode == ...` inside the loop; `contextlib.suppress` replaces try/except; no asserts on
#         `leader.ctx_progressbar` (not in the spec). A bar that was not closed makes the second block raise,
#         and a label that is still tracked shows up as an extra entry in `progressbars`. Fixes ruff B007.
@pytest.mark.parametrize('leave', [finish, fail, stop])
def test_progress_notification_cleanup(runner, make_group, progressbars, leave):
    group = make_group()

    @group.command()
    @pass_leader
    def audit(leader):
        with contextlib.suppress(ValueError), leader.progress_notification('audit'):
            leave(progress_generator(['q1', 'q2', 'q3'], 'audit'))
        # The label is no longer tracked
        list(progress_generator(['q4'], 'audit'))
        # A later notification in the same command works
        with leader.progress_notification('audit'):
            list(progress_generator(['q5', 'q6'], 'audit'))

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 0, result.output
    assert progressbars == [{'label': 'audit', 'length': 3}, {'label': 'audit', 'length': 2}]


# REVIEW: added the `exit_code` check.
def test_progress_notification_exception_propagates(runner, group):
    error = ValueError('missing receipt')

    @group.command()
    @pass_leader
    def audit(leader):
        with leader.progress_notification('audit'):
            for _ in progress_generator(['q1'], 'audit'):
                raise error

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 1
    assert result.exception is error


def test_progress_notification_while_bar_active(runner, group):
    @group.command()
    @pass_leader
    def audit(leader):
        with leader.progress_notification('audit'):
            for _ in progress_generator(['q1'], 'audit'):
                with leader.progress_notification('payroll'):
                    pass

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 1
    assert 'Error: Cannot start a progress notification while a progress bar is active' in result.output


# REVIEW: split from test_progress_notification_several_bars (removed), which branched on `nested_label`.
def test_progress_notification_nested_generators(runner, group):
    @group.command()
    @pass_leader
    def audit(leader):
        with leader.progress_notification('audit'):
            for _ in progress_generator(['q1'], 'audit'):
                list(progress_generator(['q2'], 'audit'))

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 1
    assert 'Error: Cannot raise several progress bars simultaneously' in result.output


# REVIEW: the other half of the split test above.
def test_progress_notification_nested_labels(runner, group):
    @group.command()
    @pass_leader
    def audit(leader):
        with leader.progress_notification('audit'), leader.progress_notification('payroll'):
            for _ in progress_generator(['q1'], 'audit'):
                list(progress_generator(['q2'], 'payroll'))

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 1
    assert 'Error: Cannot raise several progress bars simultaneously' in result.output


# REVIEW: removed test_progressbar_missing: it called the private `_update_progressbar` / `_end_progressbar`.
#         Through the public API these errors occur when a generator starts before the block and steps inside it,
#         and then "for stopping" replaces "for updating". That behaviour is not decided yet; proposed as an
#         `Open:` item for SPEC.md. Coverage of leader.py drops by those two `raise` lines.
