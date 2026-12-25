import sys
import warnings
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from functools import partial, wraps
from string import Template
from typing import Any

import click
from click import Context, get_current_context
from click import progressbar as progressbar_factory
from click.globals import pop_context, push_context

from ._typing import ProgressBar
from .exceptions import LeaderException, ProgressWarning
from .progress_notification import ProgressTracker


class Leader:
    """
    A winning leader.

    This class manages the communication within a specific group against the generic commands definitions.

    :param message_templates: Dictionary mapping a string key to a string template, for messages sent by key.
    """

    def __init__(self, message_templates: dict[str, str] | None = None) -> None:
        self._message_templates: dict[str, str] = message_templates if message_templates is not None else {}
        self._progressbar_factory = progressbar_factory
        self._progressbar_attr_name = '__progressbar__'

    @property
    def attrs(self) -> dict[str, Any]:
        return {}

    @property
    def ctx(self) -> Context | None:
        return get_current_context(silent=True)

    @property
    def ctx_progressbar(self) -> ProgressBar[Any] | None:
        return getattr(self.ctx, self._progressbar_attr_name, None)

    @ctx_progressbar.setter
    def ctx_progressbar(self, progressbar: ProgressBar[Any] | None) -> None:
        assert self.ctx
        setattr(self.ctx, self._progressbar_attr_name, progressbar)

    def invoke(self, group_invoke: Callable[[Context], Any], *args: Any, **kwargs: Any) -> Any:  # noqa: ARG002
        """
        Run the invocation of the group managed by this leader.

        :param group_invoke: Group callback to invoke with the active :class:`Context`.
        :param args: Additional positional arguments.
        :param kwargs: Additional keyword arguments.
        """
        if not self.ctx:
            raise LeaderException('No active Context found for group invocation')
        return group_invoke(self.ctx)

    def _echo(self, *args: Any, **kwargs: Any) -> None:
        """
        Write a message to the user.

        :param args:
        :param kwargs:
        """
        click.secho(*args, **kwargs)

    def send_message(
        self, text: str | None = None, key: str | None = None, values: Mapping[str, object] | None = None, **kwargs: Any
    ) -> None:
        """
        Echo a message to the user, given either as raw text or as a template key.
        Note: If the group has no template for the key, no message is sent.

        :param text: Raw text to echo as is.
        :param key: Key of the message template to echo.
        :param values: Dictionary mapping a placeholder name to its value.
        :param kwargs:
        """
        if key:
            if text:
                raise LeaderException('Cannot mix raw text and template key')
            if template := self._message_templates.get(key):
                text = Template(template).safe_substitute(values or {})

        if not text:
            return
        self._echo(text, **kwargs)

    def _start_progressbar(self, label: str, length: int) -> None:
        if self.ctx_progressbar is not None:
            warnings.warn(f'Cannot raise several progress bars simultaneously (label {label!r})', ProgressWarning)
            return

        progressbar = self._progressbar_factory(label=label, length=length, file=sys.stderr)
        self.ctx_progressbar = progressbar
        progressbar.__enter__()

    def _update_progressbar(self, label: str, step: int, position: int) -> None:
        if (progressbar := self.ctx_progressbar) is None:
            warnings.warn(f'Cannot find ProgressBar object for updating (label {label!r})', ProgressWarning)
            return

        progressbar.update(step, position)

    def _end_progressbar(self, label: str) -> None:
        if (progressbar := self.ctx_progressbar) is None:
            warnings.warn(f'Cannot find ProgressBar object for stopping (label {label!r})', ProgressWarning)
            return

        progressbar.__exit__(None, None, None)
        self.ctx_progressbar = None

    @contextmanager
    def progress_notification(self, label: str) -> Iterator[None]:
        """
        Display a progress bar for a task that reports its progress under the given label.
        Note: Nested progress bars are not supported.
              Only one progress bar can be active per command invocation, including across asyncio tasks.

        :param label: String identifier provided to the desired :func:`progress_generator`.
        """
        if not (ctx := self.ctx):
            raise LeaderException('No active Context found for progress notification')
        if self.ctx_progressbar is not None:
            raise LeaderException('Cannot start a progress notification while a progress bar is active')

        def in_context(callback: Callable[..., None]) -> Callable[..., None]:
            # The current Click context is thread-local, but the task may report from another thread.
            @wraps(callback)
            def wrapper(*args: Any, **kwargs: Any) -> None:
                push_context(ctx)
                try:
                    callback(*args, **kwargs)
                finally:
                    pop_context()

            return wrapper

        progress_tracker = ProgressTracker(label)
        progress_tracker.track_start(callback=partial(in_context(self._start_progressbar), label=label))
        progress_tracker.track_step(callback=partial(in_context(self._update_progressbar), label=label))
        progress_tracker.track_stop(callback=partial(in_context(self._end_progressbar), label=label))
        try:
            yield
        finally:
            progress_tracker.untrack()
            if self.ctx_progressbar is not None:
                self._end_progressbar(label)
