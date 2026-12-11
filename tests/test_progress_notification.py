import asyncio
import contextvars
import threading

import pytest

from rc_clique import progress_generator
from rc_clique.progress_notification import ProgressNotifier, ProgressTracker


def track(label):
    events = []
    tracker = ProgressTracker(label)
    tracker.track_start(lambda length: events.append(('start', length)))
    tracker.track_step(lambda step, position: events.append(('step', step, position)))
    tracker.track_stop(lambda: events.append(('stop',)))
    return tracker, events


class Backlog:
    def __init__(self, tasks, size):
        self.tasks = tasks
        self.size = size

    def __len__(self):
        return self.size

    def __iter__(self):
        yield from self.tasks
        raise RuntimeError('Out of office')


@pytest.mark.parametrize(
    'tasks, expected',
    [
        (['report', 'review', 'approve'], ['report', 'review', 'approve']),
        (('report',), ['report']),
        (range(3), [0, 1, 2]),
        ('memo', ['m', 'e', 'm', 'o']),
        ([], []),
    ],
)
def test_progress_generator_items(tasks, expected):
    assert list(progress_generator(tasks, 'items')) == expected


def test_progress_generator_notifications():
    tracker, events = track('sprint')

    assert list(progress_generator(['design', 'build', 'ship'], 'sprint')) == ['design', 'build', 'ship']
    assert events == [('start', 3), ('step', 1, 1), ('step', 1, 2), ('step', 1, 3), ('stop',)]

    tracker.untrack()


def test_progress_generator_empty():
    tracker, events = track('holiday')

    assert list(progress_generator([], 'holiday')) == []
    assert events == [('start', 0), ('stop',)]

    tracker.untrack()


def test_progress_generator_break():
    tracker, events = track('meeting')

    tasks = progress_generator(['agenda', 'minutes', 'actions', 'follow-up', 'review'], 'meeting')
    for task in tasks:
        if task == 'minutes':
            break
    tasks.close()
    assert events == [('start', 5), ('step', 1, 1), ('step', 1, 2), ('stop',)]

    tracker.untrack()


def test_progress_generator_consumer_exception():
    tracker, events = track('deadline')

    tasks = progress_generator(['draft', 'review', 'publish'], 'deadline')
    with pytest.raises(RuntimeError, match='Missed the deadline'):
        for task in tasks:
            if task == 'review':
                raise RuntimeError('Missed the deadline')
    tasks.close()
    assert events == [('start', 3), ('step', 1, 1), ('step', 1, 2), ('stop',)]

    tracker.untrack()


def test_progress_generator_iterable_exception():
    tracker, events = track('backlog')

    tasks = []
    with pytest.raises(RuntimeError, match='Out of office'):
        for task in progress_generator(Backlog(['triage', 'estimate'], size=4), 'backlog'):
            tasks.append(task)
    assert tasks == ['triage', 'estimate']
    assert events == [('start', 4), ('step', 1, 1), ('step', 1, 2), ('stop',)]

    tracker.untrack()


def test_progress_generator_unsized(caplog):
    tracker, events = track('overtime')

    tasks = (task for task in ['email', 'call'])
    with caplog.at_level('WARNING'):
        assert list(progress_generator(tasks, 'overtime')) == ['email', 'call']
    assert 'Ignoring notification request for "overtime"' in caplog.text
    assert events == []

    tracker.untrack()


@pytest.mark.parametrize('track_method', ['track_start', 'track_step', 'track_stop'])
def test_progress_generator_tracker_exception(track_method):
    def complain(**kwargs):
        raise RuntimeError('Not my job')

    tracker = ProgressTracker('complaint')
    getattr(tracker, track_method)(complain)

    with pytest.raises(RuntimeError, match='Not my job'):
        list(progress_generator(['listen', 'reply'], 'complaint'))

    tracker.untrack()


def test_progress_tracker_label():
    design_tracker, design_events = track('design')
    deploy_tracker, deploy_events = track('deploy')

    list(progress_generator(['sketch'], 'design'))
    assert design_events == [('start', 1), ('step', 1, 1), ('stop',)]
    assert deploy_events == []

    design_tracker.untrack()
    deploy_tracker.untrack()


def test_progress_tracker_thread():
    tracker, events = track('remote')

    tasks = []
    thread = threading.Thread(target=lambda: tasks.extend(progress_generator(['commute', 'work'], 'remote')))
    thread.start()
    thread.join()
    assert tasks == ['commute', 'work']
    assert events == []

    tracker.untrack()


def test_progress_tracker_fresh_context():
    # A context that never saw a tracker or generator: both must still agree on the tag.
    def run():
        tracker, events = track('onboard')
        list(progress_generator(['badge'], 'onboard'))
        tracker.untrack()
        return events

    assert contextvars.Context().run(run) == [('start', 1), ('step', 1, 1), ('stop',)]


def test_progress_tracker_separate_fresh_contexts():
    tracker_context = contextvars.Context()
    tracker, events = tracker_context.run(track, 'offboard')

    contextvars.Context().run(lambda: list(progress_generator(['laptop'], 'offboard')))
    assert events == []

    tracker_context.run(tracker.untrack)


def run_in_copied_context(func):
    contextvars.copy_context().run(func)


def run_in_task(func):
    async def task():
        func()

    async def main():
        await asyncio.create_task(task())

    asyncio.run(main())


@pytest.mark.parametrize('run', [run_in_copied_context, run_in_task])
def test_progress_tracker_copied_context(run):
    tracker, events = track('delegate')

    run(lambda: list(progress_generator(['assign', 'check'], 'delegate')))
    assert events == [('start', 2), ('step', 1, 1), ('step', 1, 2), ('stop',)]

    tracker.untrack()


def test_progress_tracker_untrack():
    tracker, events = track('resign')
    other_tracker, other_events = track('resign')

    tracker.untrack()
    list(progress_generator(['notice', 'handover'], 'resign'))
    assert events == []
    assert other_events == []


def test_progress_notifier_start():
    tracker, events = track('kickoff')

    ProgressNotifier('kickoff', 7).notify_start()
    assert events == [('start', 7)]

    tracker.untrack()


def test_progress_notifier_step_clamped():
    tracker, events = track('quota')

    notifier = ProgressNotifier('quota', 3)
    notifier.notify_start()
    notifier.notify_step(2)
    notifier.notify_step(5)
    notifier.notify_step()
    assert events == [('start', 3), ('step', 2, 2), ('step', 1, 3), ('step', 0, 3)]

    tracker.untrack()


def test_progress_notifier_restart():
    tracker, events = track('rehire')

    notifier = ProgressNotifier('rehire', 2)
    notifier.notify_start()
    notifier.notify_step()
    notifier.notify_stop()
    notifier.notify_start()
    notifier.notify_step()
    assert events == [('start', 2), ('step', 1, 1), ('stop',), ('start', 2), ('step', 1, 1)]

    tracker.untrack()
