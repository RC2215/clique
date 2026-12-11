import click
import pytest

from rc_clique import CliqueException, CliqueGroup, Leader, LeaderException, pass_leader, progress_generator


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


class RecordingLead(Leader):
    """Leader that records the arguments of every progress bar it creates."""

    bars = []

    def __init__(self, message_templates=None):
        super().__init__(message_templates)
        factory = self._progressbar_factory

        def recording_factory(**kwargs):
            RecordingLead.bars.append(kwargs)
            return factory(**kwargs)

        self._progressbar_factory = recording_factory


@pytest.fixture
def recording_lead():
    RecordingLead.bars = []
    yield RecordingLead
    RecordingLead.bars = []


def make_group(leader_class=Leader, message_templates=None):
    @click.group(cls=CliqueGroup, leader_class=leader_class, message_templates=message_templates)
    def group():
        pass

    return group


# --- ctx / attrs / invoke ---


def test_ctx_outside_context():
    assert Leader().ctx is None


def test_attrs_default():
    assert Leader().attrs == {}


def test_ctx_inside_command(runner):
    group = make_group()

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
def test_send_message(runner, kwargs, expected):
    group = make_group(message_templates={'greet': 'Hello $name!', 'empty': ''})

    @group.command()
    @pass_leader
    def announce(leader):
        leader.send_message(**kwargs)

    result = runner.invoke(group, ['announce'])
    assert result.exit_code == 0, result.output
    assert result.output == expected


def test_send_message_key_without_templates(runner):
    group = make_group()

    @group.command()
    @pass_leader
    def announce(leader):
        leader.send_message(key='greet')

    result = runner.invoke(group, ['announce'])
    assert result.exit_code == 0, result.output
    assert result.output == ''


def test_send_message_text_and_key(runner):
    group = make_group(message_templates={'greet': 'Hello'})

    @group.command()
    @pass_leader
    def announce(leader):
        leader.send_message('Hi', key='greet')

    result = runner.invoke(group, ['announce'])
    assert result.exit_code == 1
    assert 'Error: Cannot mix raw text and template key' in result.output


def test_send_message_err(runner):
    group = make_group()

    @group.command()
    @pass_leader
    def escalate(leader):
        leader.send_message('to stdout')
        leader.send_message('to stderr', err=True)

    result = runner.invoke(group, ['escalate'])
    assert result.exit_code == 0
    assert result.stdout == 'to stdout\n'
    assert result.stderr == 'to stderr\n'


def test_send_message_no_newline(runner):
    group = make_group()

    @group.command()
    @pass_leader
    def memo(leader):
        leader.send_message('one', nl=False)
        leader.send_message('two')

    result = runner.invoke(group, ['memo'])
    assert result.output == 'onetwo\n'


def test_send_message_color(runner):
    group = make_group()

    @group.command()
    @pass_leader
    def alert(leader):
        leader.send_message('urgent', fg='red')

    result = runner.invoke(group, ['alert'], color=True)
    assert result.output == click.style('urgent', fg='red') + '\n'


def test_send_message_templates_per_group(runner):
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


def test_progress_notification_shows_bar(runner, recording_lead):
    group = make_group(leader_class=recording_lead)

    @group.command()
    @pass_leader
    def audit(leader):
        with leader.progress_notification('audit'):
            items = list(progress_generator(['q1', 'q2', 'q3'], 'audit'))
        leader.send_message(','.join(items))

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 0, result.output
    assert result.output == 'audit\nq1,q2,q3\n'
    assert recording_lead.bars == [{'label': 'audit', 'length': 3}]


@pytest.mark.parametrize('inside', [True, False])
def test_progress_notification_ignores_other_generators(runner, recording_lead, inside):
    group = make_group(leader_class=recording_lead)

    @group.command()
    @pass_leader
    def audit(leader):
        if inside:
            with leader.progress_notification('audit'):
                list(progress_generator(['q1', 'q2'], 'payroll'))
        else:
            with leader.progress_notification('audit'):
                pass
            list(progress_generator(['q1', 'q2'], 'audit'))

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 0, result.output
    assert result.output == ''
    assert recording_lead.bars == []


@pytest.mark.parametrize('exit_mode', ['normal', 'exception', 'break'])
def test_progress_notification_cleanup(runner, recording_lead, exit_mode):
    group = make_group(leader_class=recording_lead)

    @group.command()
    @pass_leader
    def audit(leader):
        try:
            with leader.progress_notification('audit'):
                tasks = progress_generator(['q1', 'q2', 'q3'], 'audit')
                for task in tasks:
                    if exit_mode == 'exception':
                        raise ValueError('missing receipt')
                    if exit_mode == 'break':
                        break
                    assert leader.ctx_progressbar is not None
        except ValueError:
            pass

        assert leader.ctx_progressbar is None
        # The label is no longer tracked
        list(progress_generator(['q4'], 'audit'))
        assert len(recording_lead.bars) == 1
        # A later notification in the same command works
        with leader.progress_notification('audit'):
            list(progress_generator(['q5', 'q6'], 'audit'))
        assert leader.ctx_progressbar is None

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 0, result.output
    assert recording_lead.bars == [{'label': 'audit', 'length': 3}, {'label': 'audit', 'length': 2}]


def test_progress_notification_exception_propagates(runner):
    group = make_group()
    error = ValueError('missing receipt')

    @group.command()
    @pass_leader
    def audit(leader):
        with leader.progress_notification('audit'):
            for _ in progress_generator(['q1'], 'audit'):
                raise error

    result = runner.invoke(group, ['audit'])
    assert result.exception is error


def test_progress_notification_while_bar_active(runner):
    group = make_group()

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


@pytest.mark.parametrize('nested_label', ['audit', 'payroll'])
def test_progress_notification_several_bars(runner, nested_label):
    group = make_group()

    @group.command()
    @pass_leader
    def audit(leader):
        with leader.progress_notification('audit'):
            if nested_label == 'audit':
                for _ in progress_generator(['q1'], 'audit'):
                    list(progress_generator(['q2'], 'audit'))
            else:
                with leader.progress_notification('payroll'):
                    for _ in progress_generator(['q1'], 'audit'):
                        list(progress_generator(['q2'], 'payroll'))

    result = runner.invoke(group, ['audit'])
    assert result.exit_code == 1
    assert 'Error: Cannot raise several progress bars simultaneously' in result.output


@pytest.mark.parametrize(
    'method, args, message',
    [
        ('_update_progressbar', (1, 1), 'Cannot find ProgressBar object for updating'),
        ('_end_progressbar', (), 'Cannot find ProgressBar object for stopping'),
    ],
)
def test_progressbar_missing(method, args, message):
    leader = Leader()
    with click.Context(click.Command('audit')):
        with pytest.raises(LeaderException, match=message):
            getattr(leader, method)(*args)


# --- pass_leader without a Leader ---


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
