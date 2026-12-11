import asyncio
import contextvars
import threading

import pytest

from rc_clique import progress_generator
from rc_clique.progress_notification import ProgressNotifier, ProgressTracker


# REVIEW: `track` is now a fixture that untracks every tracker it created at teardown, so a failing assertion can no
#         longer leak listeners into later tests. It returns the events only; the tests no longer call `untrack()`.
@pytest.fixture(scope='function')
def track():
    trackers = []

    def track(label):
        events = []
        tracker = ProgressTracker(label)
        tracker.track_start(lambda length: events.append(('start', length)))
        tracker.track_step(lambda step, position: events.append(('step', step, position)))
        tracker.track_stop(lambda: events.append(('stop',)))
        trackers.append(tracker)
        return events

    yield track
    for tracker in trackers:
        tracker.untrack()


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


def test_progress_generator_notifications(track):
    events = track('sprint')

    assert list(progress_generator(['design', 'build', 'ship'], 'sprint')) == ['design', 'build', 'ship']
    assert events == [('start', 3), ('step', 1, 1), ('step', 1, 2), ('step', 1, 3), ('stop',)]


def test_progress_generator_empty(track):
    events = track('holiday')

    assert list(progress_generator([], 'holiday')) == []
    assert events == [('start', 0), ('stop',)]


def test_progress_generator_break(track):
    events = track('meeting')

    tasks = progress_generator(['agenda', 'minutes', 'actions', 'follow-up', 'review'], 'meeting')
    for task in tasks:
        if task == 'minutes':
            break
    tasks.close()
    assert events == [('start', 5), ('step', 1, 1), ('step', 1, 2), ('stop',)]


def test_progress_generator_consumer_exception(track):
    events = track('deadline')

    tasks = progress_generator(['draft', 'review', 'publish'], 'deadline')
    with pytest.raises(RuntimeError, match='Missed the deadline'):
        for task in tasks:
            if task == 'review':
                raise RuntimeError('Missed the deadline')
    tasks.close()
    assert events == [('start', 3), ('step', 1, 1), ('step', 1, 2), ('stop',)]


def test_progress_generator_iterable_exception(track):
    events = track('backlog')

    tasks = []
    with pytest.raises(RuntimeError, match='Out of office'):
        for task in progress_generator(Backlog(['triage', 'estimate'], size=4), 'backlog'):
            tasks.append(task)
    assert tasks == ['triage', 'estimate']
    assert events == [('start', 4), ('step', 1, 1), ('step', 1, 2), ('stop',)]


def test_progress_generator_unsized(track, caplog):
    events = track('overtime')

    tasks = (task for task in ['email', 'call'])
    with caplog.at_level('WARNING'):
        assert list(progress_generator(tasks, 'overtime')) == ['email', 'call']
    assert 'Ignoring notification request for "overtime"' in caplog.text
    assert events == []


# REVIEW: `request.addfinalizer(tracker.untrack)` instead of `untrack()` on the last line: cleanup also runs when
#         the test fails. (This test needs its own callback, so it does not use the `track` fixture.)
@pytest.mark.parametrize('track_method', ['track_start', 'track_step', 'track_stop'])
def test_progress_generator_tracker_exception(request, track_method):
    def complain(**kwargs):
        raise RuntimeError('Not my job')

    tracker = ProgressTracker('complaint')
    request.addfinalizer(tracker.untrack)
    getattr(tracker, track_method)(complain)

    with pytest.raises(RuntimeError, match='Not my job'):
        list(progress_generator(['listen', 'reply'], 'complaint'))


def test_progress_tracker_label(track):
    design_events = track('design')
    deploy_events = track('deploy')

    list(progress_generator(['sketch'], 'design'))
    assert design_events == [('start', 1), ('step', 1, 1), ('stop',)]
    assert deploy_events == []


def run_in_thread(func):
    thread = threading.Thread(target=func)
    thread.start()
    thread.join()


def run_in_fresh_context(func):
    contextvars.Context().run(func)


# REVIEW: merged test_progress_tracker_thread and test_progress_tracker_separate_fresh_contexts (removed): one spec
#         item, "a generator in another context does not reach the tracker". The fresh-context case no longer runs
#         `untrack` inside the tracker's context: the tag is fixed when the tracker is created.
@pytest.mark.parametrize('run', [run_in_thread, run_in_fresh_context])
def test_progress_tracker_other_context(track, run):
    events = track('remote')

    tasks = []
    run(lambda: tasks.extend(progress_generator(['commute', 'work'], 'remote')))
    assert tasks == ['commute', 'work']
    assert events == []


def test_progress_tracker_fresh_context(track):
    # A context that never saw a tracker or generator: both must still agree on the tag.
    def run():
        events = track('onboard')
        list(progress_generator(['badge'], 'onboard'))
        return events

    assert contextvars.Context().run(run) == [('start', 1), ('step', 1, 1), ('stop',)]


def run_in_copied_context(func):
    contextvars.copy_context().run(func)


def run_in_task(func):
    async def task():
        func()

    async def main():
        await asyncio.create_task(task())

    asyncio.run(main())


@pytest.mark.parametrize('run', [run_in_copied_context, run_in_task])
def test_progress_tracker_copied_context(track, run):
    events = track('delegate')

    run(lambda: list(progress_generator(['assign', 'check'], 'delegate')))
    assert events == [('start', 2), ('step', 1, 1), ('step', 1, 2), ('stop',)]


# REVIEW: untracks with a new tracker for the label, which states the spec item directly ("`untrack()` disconnects
#         every listener for the label"); this also removes the unused `other_tracker` variable.
def test_progress_tracker_untrack(track):
    events = track('resign')
    other_events = track('resign')

    ProgressTracker('resign').untrack()
    list(progress_generator(['notice', 'handover'], 'resign'))
    assert events == []
    assert other_events == []


def test_progress_notifier_start(track):
    events = track('kickoff')

    ProgressNotifier('kickoff', 7).notify_start()
    assert events == [('start', 7)]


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
