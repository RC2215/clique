import asyncio
import contextvars
import threading
from unittest.mock import Mock

import pytest

from rc_clique import progress_generator
from rc_clique.progress_notification import ProgressNotifier, ProgressTracker


@pytest.fixture
def make_tracker():
    trackers = []

    def _make_tracker(label):
        tracker = ProgressTracker(label)
        trackers.append(tracker)
        return tracker

    yield _make_tracker
    for tracker in trackers:
        tracker.untrack()


@pytest.fixture
def track(make_tracker):
    def _track(label):
        events = []
        tracker = make_tracker(label)
        tracker.track_start(lambda length: events.append(('start', length)))
        tracker.track_step(lambda step, position: events.append(('step', step, position)))
        tracker.track_stop(lambda: events.append(('stop',)))
        return events

    return _track


@pytest.mark.parametrize(
    'tasks, expected',
    [
        (['#1', '#2', '#3'], ['#1', '#2', '#3']),
        (range(3), [0, 1, 2]),
        ('Clique', ['C', 'l', 'i', 'q', 'u', 'e']),
        ([], []),
    ],
)
def test_progress_generator_without_trackers(tasks, expected):
    assert list(progress_generator(tasks, 'items')) == expected


@pytest.mark.parametrize(
    'tasks, expected',
    [
        (['design', 'build', 'ship'], [('start', 3), ('step', 1, 1), ('step', 1, 2), ('step', 1, 3), ('stop',)]),
        ([], [('start', 0), ('stop',)]),
    ],
)
def test_progress_generator_with_trackers(track, tasks, expected):
    events = track('sprint')

    assert list(progress_generator(tasks, 'sprint')) == tasks
    assert events == expected


def test_progress_generator_consumer_stops_early(track):
    break_events = track('deadline')
    error_events = track('overtime')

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
    class Backlog:
        def __init__(self, tasks, size):
            self.tasks = tasks
            self.size = size

        def __len__(self):
            return self.size

        def __iter__(self):
            yield from self.tasks
            raise RuntimeError('Out of office')

    events = track('backlog')

    tasks = []
    with pytest.raises(RuntimeError, match='Out of office'):  # noqa: PT012
        for task in progress_generator(Backlog(['triage', 'estimate'], size=4), 'backlog'):
            tasks.append(task)
    assert tasks == ['triage', 'estimate']
    assert events == [('start', 4), ('step', 1, 1), ('step', 1, 2), ('stop',)]


def test_progress_generator_unsized(track, caplog):
    events = track('meetings')

    tasks = (task for task in ['standup', 'planning', 'retro'])
    with caplog.at_level('WARNING'):
        assert list(progress_generator(tasks, 'meetings')) == ['standup', 'planning', 'retro']
    assert 'Ignoring notification request for "meetings"' in caplog.text
    assert events == []


@pytest.mark.parametrize(
    'track_method, received',
    [('track_start', []), ('track_step', ['listen']), ('track_stop', ['listen', 'reply'])],
)
def test_progress_generator_tracker_exception_stops_iteration(make_tracker, track_method, received):
    tracker = make_tracker('feedback')
    getattr(tracker, track_method)(Mock(side_effect=RuntimeError('Not my job')))

    tasks = progress_generator(['listen', 'reply'], 'feedback')
    handled = []
    with pytest.raises(RuntimeError, match='Not my job'):
        handled.extend(tasks)
    assert handled == received
    assert list(tasks) == []


def test_progress_tracker_label(track):
    design_events = track('design')
    deploy_events = track('deploy')

    list(progress_generator(['sketch'], 'design'))
    assert design_events == [('start', 1), ('step', 1, 1), ('stop',)]
    assert deploy_events == []


def test_progress_tracker_other_context(track):
    events = track('remote')

    thread_tasks = []
    thread = threading.Thread(target=lambda: thread_tasks.extend(progress_generator(['commute'], 'remote')))
    thread.start()
    thread.join()
    context_tasks = contextvars.Context().run(lambda: list(progress_generator(['work'], 'remote')))

    assert thread_tasks == ['commute']
    assert context_tasks == ['work']
    assert events == []


def test_progress_tracker_copied_context(track):
    events = track('remote')

    async def work():
        return list(progress_generator(['work'], 'remote'))

    context_tasks = contextvars.copy_context().run(lambda: list(progress_generator(['commute'], 'remote')))
    task_tasks = asyncio.run(work())

    assert context_tasks == ['commute']
    assert task_tasks == ['work']
    assert events == [('start', 1), ('step', 1, 1), ('stop',)] * 2


def test_progress_tracker_fresh_context(track):
    def run():
        events = track('onboard')
        list(progress_generator(['badge'], 'onboard'))
        return events

    assert contextvars.Context().run(run) == [('start', 1), ('step', 1, 1), ('stop',)]


def test_progress_tracker_untrack(track):
    other_events = track('resign')
    events = []
    tracker = ProgressTracker('resign')
    tracker.track_start(lambda length: events.append(('start', length)))
    tracker.track_step(lambda step, position: events.append(('step', step, position)))
    tracker.track_stop(lambda: events.append(('stop',)))

    tracker.untrack()
    list(progress_generator(['notice', 'handover'], 'resign'))
    assert events == []
    assert other_events == [('start', 2), ('step', 1, 1), ('step', 1, 2), ('stop',)]


def test_progress_tracker_untrack_other_context(track):
    events = track('relocate')

    thread = threading.Thread(target=lambda: ProgressTracker('relocate').untrack())
    thread.start()
    thread.join()
    list(progress_generator(['pack'], 'relocate'))
    assert events == [('start', 1), ('step', 1, 1), ('stop',)]


def test_progress_notifier_step_clamped(track):
    events = track('quota')

    notifier = ProgressNotifier('quota', 3)
    notifier.notify_start()
    notifier.notify_step(2)
    notifier.notify_step(5)
    notifier.notify_step()
    assert events == [('start', 3), ('step', 2, 2), ('step', 1, 3), ('step', 0, 3)]


def test_progress_notifier_restart(track):
    events = track('rehire')

    notifier = ProgressNotifier('rehire', 2)
    notifier.notify_start()
    notifier.notify_step()
    notifier.notify_stop()
    notifier.notify_start()
    notifier.notify_step()
    assert events == [('start', 2), ('step', 1, 1), ('stop',), ('start', 2), ('step', 1, 1)]
