import asyncio
import contextlib
import contextvars
import threading

import click
import pytest

from rc_clique import (
    CliqueException,
    CliqueGroup,
    Leader,
    LeaderException,
    ProgressWarning,
    pass_leader,
    progress_generator,
)


class TechLead(Leader):
    pass


def test_leader_defaults():
    assert Leader().ctx is None
    assert Leader().attrs == {}


def test_leader_invoke_context():
    leader = Leader()

    with pytest.raises(LeaderException, match='No active Context found for group invocation'):
        leader.invoke(lambda _ctx: None)

    ctx = click.Context(click.Command('deliver'))
    with ctx:
        assert leader.invoke(lambda active_ctx: active_ctx) is ctx


@pytest.mark.parametrize('leader_class', [Leader, TechLead])
def test_pass_leader(runner, leader_class):
    @click.group(cls=CliqueGroup, leader_class=leader_class)
    def group():
        pass

    @group.command()
    @click.option('--title', default='lead')
    @pass_leader
    def promote(leader, title):
        click.echo(type(leader).__name__)
        leader.send_message(f'Promoted to {title}')

    result = runner.invoke(group, ['promote', '--title', 'manager'])
    assert result.exit_code == 0
    assert result.output == f'{leader_class.__name__}\nPromoted to manager\n'


def test_pass_leader_nested(runner):
    @click.group(cls=CliqueGroup, message_templates={'who': 'Company'})
    def company():
        pass

    @company.group(cls=CliqueGroup, message_templates={'who': 'Team'})
    def team():
        pass

    @company.group()
    def department():
        pass

    @click.command()
    @pass_leader
    def promote(leader):
        leader.send_message(key='who')

    team.add_command(promote)
    department.add_command(promote)

    result = runner.invoke(company, ['team', 'promote'])
    assert result.exit_code == 0
    assert result.output == 'Team\n'

    result = runner.invoke(company, ['department', 'promote'])
    assert result.exit_code == 0
    assert result.output == ''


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
    assert 'No Leader object found' in result.output


def test_leader_ctx_inside_command(runner, group):
    @group.command()
    @click.pass_context
    @pass_leader
    def onboard(leader, ctx):
        click.echo(leader.ctx is ctx)

    result = runner.invoke(group, ['onboard'])
    assert result.exit_code == 0
    assert result.output == 'True\n'


def test_send_message_text(runner, group):
    @group.command()
    @pass_leader
    def announce(leader):
        leader.send_message('Meeting at noon')

    result = runner.invoke(group, ['announce'])
    assert result.exit_code == 0
    assert result.output == 'Meeting at noon\n'


def test_send_message_key(runner):
    @click.group(cls=CliqueGroup, message_templates={'message': 'Meeting at $time'})
    def group():
        pass

    @group.command()
    @pass_leader
    def announce(leader):
        kwargs = {'key': 'message', 'values': {'time': 'noon'}}
        leader.send_message(**kwargs)
        leader.send_message('', **kwargs)

    result = runner.invoke(group, ['announce'])
    assert result.exit_code == 0
    assert result.output == 'Meeting at noon\nMeeting at noon\n'


def test_send_message_missing_placeholder(runner):
    @click.group(cls=CliqueGroup, message_templates={'message': 'Meeting at $time'})
    def group():
        pass

    @group.command()
    @pass_leader
    def announce(leader):
        leader.send_message(key='message')
        leader.send_message(key='message', values={'when': 'noon'})

    result = runner.invoke(group, ['announce'])
    assert result.exit_code == 0
    assert result.output == 'Meeting at $time\nMeeting at $time\n'


def test_send_empty_message(runner):
    @click.group(cls=CliqueGroup, message_templates={'empty': ''})
    def group():
        pass

    @group.command()
    @pass_leader
    def announce(leader):
        leader.send_message(key='unknown')
        leader.send_message(key='empty')
        leader.send_message('')
        leader.send_message()

    result = runner.invoke(group, ['announce'])
    assert result.exit_code == 0
    assert result.output == ''


def test_send_message_text_and_key(runner):
    @click.group(cls=CliqueGroup, message_templates={'greet': 'Hello'})
    def group():
        pass

    @group.command()
    @pass_leader
    def announce(leader):
        leader.send_message('Hello', key='greet')

    result = runner.invoke(group, ['announce'])
    assert result.exit_code == 1
    assert 'Cannot mix raw text and template key' in result.output


@pytest.mark.parametrize(
    'kwargs, stdout, stderr', [({'err': True}, '', 'Escalated\n'), ({'nl': False}, 'Escalated', '')]
)
def test_send_message_kwargs(runner, group, kwargs, stdout, stderr):
    @group.command()
    @pass_leader
    def escalate(leader):
        leader.send_message('Escalated', **kwargs)

    result = runner.invoke(group, ['escalate'])
    assert result.exit_code == 0
    assert result.stdout == stdout
    assert result.stderr == stderr


def test_send_message_color(runner, group):
    @group.command()
    @pass_leader
    def alert(leader):
        leader.send_message('urgent', fg='red', nl=False)

    result = runner.invoke(group, ['alert'], color=True)
    assert result.exit_code == 0
    assert result.output == click.style('urgent', fg='red')


def test_send_message_templates_per_group(runner):
    @click.group(cls=CliqueGroup, message_templates={'status': 'Sales on track'})
    def sales():
        pass

    @click.group(cls=CliqueGroup, message_templates={'status': 'Support on track'})
    def support():
        pass

    @click.command()
    @pass_leader
    def report(leader):
        leader.send_message(key='status')

    sales.add_command(report)
    support.add_command(report)

    result = runner.invoke(sales, ['report'])
    assert result.exit_code == 0
    assert result.output == 'Sales on track\n'

    result = runner.invoke(support, ['report'])
    assert result.exit_code == 0
    assert result.output == 'Support on track\n'


def test_progress_notification_shows_bar(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        with leader.progress_notification('inspect'):
            for task in progress_generator(['q1', 'q2', 'q3'], 'inspect'):
                leader.send_message(f'{task}: {leader.ctx_progressbar.pos}/{leader.ctx_progressbar.length}')

    result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 0
    assert result.stdout == 'q1: 0/3\nq2: 1/3\nq3: 2/3\n'
    assert result.stderr == 'inspect\n'


def test_progress_notification_ignores_other_labels(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        with leader.progress_notification('inspect'):
            list(progress_generator(['q1', 'q2'], 'search'))

    result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 0
    assert result.output == ''


def test_progress_notification_ignores_generators_outside(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        with leader.progress_notification('inspect'):
            pass
        list(progress_generator(['q1', 'q2'], 'inspect'))

    result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 0
    assert result.output == ''


def test_progress_notification_cleanup(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        with contextlib.suppress(ValueError):
            with leader.progress_notification('exception'):
                failed_tasks = progress_generator(['q1', 'q2'], 'exception')
                for _ in failed_tasks:
                    raise ValueError()

        with leader.progress_notification('break'):
            stopped_tasks = progress_generator(['q3', 'q4'], 'break')
            for _ in stopped_tasks:
                break

        with leader.progress_notification('regular'):
            list(progress_generator(['q5', 'q6'], 'regular'))

        for label in ('exception', 'break', 'regular'):
            list(progress_generator(['q7'], label))

    result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 0
    assert result.stdout == ''
    assert result.stderr == 'exception\nbreak\nregular\n'


def test_progress_notification_exception_propagates(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        with leader.progress_notification('inspect'):
            for _ in progress_generator(['q1'], 'inspect'):
                raise ValueError()

    result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 1
    assert isinstance(result.exception, ValueError)


def test_progress_notification_outside_context():
    with pytest.raises(LeaderException, match='No active Context found for progress notification'):
        with Leader().progress_notification('inspect'):
            pass


def test_progress_notification_while_bar_active(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        with leader.progress_notification('inspect'):
            for _ in progress_generator(['q1'], 'inspect'):
                with leader.progress_notification('search'):
                    pass

    result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 1
    assert 'Cannot start a progress notification while a progress bar is active' in result.output


def test_progress_notification_nested_generators(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        with leader.progress_notification('inspect'):
            for _ in progress_generator(['q1'], 'inspect'):
                list(progress_generator(['q2'], 'inspect'))

    with pytest.warns(ProgressWarning) as record:
        result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 0
    assert any('Cannot raise several progress bars simultaneously' in str(w.message) for w in record)


def test_progress_notification_nested_labels(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        with leader.progress_notification('inspect'):
            with leader.progress_notification('search'):
                for _ in progress_generator(['q1'], 'inspect'):
                    list(progress_generator(['q2'], 'search'))

    with pytest.warns(ProgressWarning) as record:
        result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 0
    assert any('Cannot raise several progress bars simultaneously' in str(w.message) for w in record)


def test_progress_notification_generator_started_before(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        tasks = progress_generator(['q1', 'q2'], 'inspect')
        next(tasks)
        with leader.progress_notification('inspect'):
            next(tasks)

    with pytest.warns(ProgressWarning, match='^Cannot find ProgressBar object for updating'):
        result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 0


def test_progress_notification_to_thread(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        async def inspect_tasks():
            tasks = progress_generator(['q1', 'q2', 'q3'], 'inspect')
            while task := await asyncio.to_thread(next, tasks, None):
                leader.send_message(f'{task}: {leader.ctx_progressbar.pos}/{leader.ctx_progressbar.length}')

        with leader.progress_notification('inspect'):
            asyncio.run(inspect_tasks())
            click.echo(leader.ctx_progressbar is None)

    result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 0
    assert result.stdout == 'q1: 0/3\nq2: 1/3\nq3: 2/3\nTrue\n'
    assert result.stderr == 'inspect\n'


def test_progress_notification_ignores_other_threads(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        with leader.progress_notification('inspect'):
            for task in progress_generator(['q1', 'q2'], 'inspect'):
                thread = threading.Thread(target=lambda: list(progress_generator(['q3'], 'inspect')))
                thread.start()
                thread.join()
                leader.send_message(f'{task}: {leader.ctx_progressbar.pos}/{leader.ctx_progressbar.length}')

    result = runner.invoke(group, ['inspect'])
    assert result.exit_code == 0
    assert result.stdout == 'q1: 0/2\nq2: 1/2\n'
    assert result.stderr == 'inspect\n'


def test_progress_notification_ignores_background_tasks(runner, group):
    @group.command()
    @pass_leader
    def inspect(leader):
        async def inspect_tasks():
            with leader.progress_notification('inspect'):
                for task in progress_generator(['q1', 'q2'], 'inspect'):
                    await asyncio.sleep(0)
                    leader.send_message(f'{task}: {leader.ctx_progressbar.pos}/{leader.ctx_progressbar.length}')

        async def search_tasks():
            for _ in progress_generator(['q3', 'q4', 'q5'], 'inspect'):
                await asyncio.sleep(0)

        async def run_tasks():
            await asyncio.gather(inspect_tasks(), search_tasks())

        asyncio.run(run_tasks())

    # Tasks are isolated only if no progress was reported before they were created, as in a new process.
    result = contextvars.Context().run(runner.invoke, group, ['inspect'])
    assert result.exit_code == 0
    assert result.stdout == 'q1: 0/2\nq2: 1/2\n'
    assert result.stderr == 'inspect\n'
