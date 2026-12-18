import asyncio
import contextvars
import threading

import pytest

from rc_clique import progress_generator
from rc_clique.progress_notification import ProgressNotifier, ProgressTracker


@pytest.fixture
def track():
    trackers = []

    def _track(label):
        events = []
        progress_tracker = ProgressTracker(label)
        trackers.append(progress_tracker)
        progress_tracker.track_start(lambda length: events.append(('start', length)))
        progress_tracker.track_step(lambda step, position: events.append(('step', step, position)))
        progress_tracker.track_stop(lambda: events.append(('stop',)))
        return progress_tracker, events

    yield _track
    for tracker in trackers:
        tracker.untrack()


@pytest.mark.parametrize(
    'tasks, expected',
    [
        (['design', 'develop', 'deliver'], [('start', 3), ('step', 1, 1), ('step', 1, 2), ('step', 1, 3), ('stop',)]),
        (range(2), [('start', 2), ('step', 1, 1), ('step', 1, 2), ('stop',)]),
        ([], [('start', 0), ('stop',)]),
    ],
)
def test_progress_generator_with_trackers(track, tasks, expected):
    _, events = track('sprint')

    assert list(progress_generator(tasks, 'sprint')) == list(tasks)
    assert events == expected


def test_progress_generator_break(track):
    _, break_events = track('deadline')
    _, error_events = track('overtime')

    for task in progress_generator(['draft', 'review', 'publish'], 'deadline'):
        if task == 'review':
            break
    assert break_events == [('start', 3), ('step', 1, 1), ('stop',)]

    error = 'Missed the deadline'
    with pytest.raises(RuntimeError, match=error):  # noqa: PT012
        for task in progress_generator(['draft', 'review', 'publish'], 'overtime'):
            if task == 'review':
                raise RuntimeError(error)
    assert error_events == [('start', 3), ('step', 1, 1), ('stop',)]


def test_progress_generator_iterable_exception(track):
    _, events = track('backlog')
    error = 'Out of office'

    class Backlog:
        def __init__(self, tasks, size):
            self.tasks = tasks
            self.size = size

        def __len__(self):
            return self.size

        def __iter__(self):
            yield from self.tasks
            raise RuntimeError(error)

    tasks = []
    with pytest.raises(RuntimeError, match=error):  # noqa: PT012
        for task in progress_generator(Backlog(['triage', 'estimate'], size=4), 'backlog'):
            tasks.append(task)
    assert tasks == ['triage', 'estimate']
    assert events == [('start', 4), ('step', 1, 1), ('step', 1, 2), ('stop',)]


def test_progress_generator_unsized(track, caplog):
    _, events = track('meetings')

    tasks = (task for task in ['overview', 'planning', 'retro'])
    with caplog.at_level('WARNING'):
        assert list(progress_generator(tasks, 'meetings')) == ['overview', 'planning', 'retro']
    assert 'Ignoring notification request for "meetings"' in caplog.text
    assert events == []


def test_progress_tracker_label(track):
    _, design_events = track('design')
    _, deploy_events = track('deploy')

    list(progress_generator(['version #5'], 'design'))
    assert design_events == [('start', 1), ('step', 1, 1), ('stop',)]
    assert deploy_events == []


def test_progress_tracker_other_context(track):
    _, events = track('remote')

    thread_tasks = []
    thread = threading.Thread(target=lambda: thread_tasks.extend(progress_generator(['commute'], 'remote')))
    thread.start()
    thread.join()
    context_tasks = contextvars.Context().run(lambda: list(progress_generator(['work'], 'remote')))

    assert thread_tasks == ['commute']
    assert context_tasks == ['work']
    assert events == []


def test_progress_tracker_copied_context(track):
    _, events = track('remote')

    async def work():
        return list(progress_generator(['work'], 'remote'))

    context_tasks = contextvars.copy_context().run(lambda: list(progress_generator(['commute'], 'remote')))
    task_tasks = asyncio.run(work())

    assert context_tasks == ['commute']
    assert task_tasks == ['work']
    assert events == [('start', 1), ('step', 1, 1), ('stop',)] * 2


def test_progress_tracker_untrack(track):
    tracker, events = track('resign')
    _, other_events = track('resign')

    tracker.untrack()
    list(progress_generator(['notice', 'handover'], 'resign'))
    assert events == []
    assert other_events == [('start', 2), ('step', 1, 1), ('step', 1, 2), ('stop',)]


def test_progress_tracker_untrack_other_context(track):
    _, events = track('relocate')

    thread = threading.Thread(target=lambda: ProgressTracker('relocate').untrack())
    thread.start()
    thread.join()
    list(progress_generator(['pack'], 'relocate'))
    assert events == [('start', 1), ('step', 1, 1), ('stop',)]


def test_progress_notifier_step_limit(track):
    _, events = track('task')

    notifier = ProgressNotifier('task', 3)
    notifier.notify_start()
    notifier.notify_step(2)
    notifier.notify_step(5)
    notifier.notify_step()
    assert events == [('start', 3), ('step', 2, 2), ('step', 1, 3), ('step', 0, 3)]


def test_progress_notifier_restart(track):
    _, events = track('task')

    notifier = ProgressNotifier('task', 2)
    notifier.notify_start()
    notifier.notify_step()
    notifier.notify_stop()
    notifier.notify_start()
    notifier.notify_step()
    assert events == [('start', 2), ('step', 1, 1), ('stop',), ('start', 2), ('step', 1, 1)]
