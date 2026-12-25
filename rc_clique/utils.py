from collections.abc import Callable
from copy import copy
from functools import partial, update_wrapper, wraps
from typing import Any, Concatenate, Final, ParamSpec, TypeVar

from click import Command, Context, Group, get_current_context

from .core import CliqueGroup
from .exceptions import CliqueException
from .leader import Leader

P = ParamSpec('P')
R = TypeVar('R')
L = TypeVar('L', bound=Leader)
C = TypeVar('C', bound=Command)

_COMMAND_ATTR_NAMES: Final[frozenset[str]] = frozenset(
    (
        'context_settings',
        'help',
        'epilog',
        'short_help',
        'options_metavar',
        'add_help_option',
        'no_args_is_help',
        'hidden',
        'deprecated',
    )
)


def _find_leader(ctx: Context | None) -> Leader | None:
    while ctx is not None:
        cmd = ctx.command
        if isinstance(cmd, CliqueGroup):
            return getattr(cmd, '_leader', None)

        ctx = ctx.parent

    return None


def pass_leader(func: Callable[Concatenate[L, P], R]) -> Callable[P, R]:
    """
    Inject the current Leader instance into the decorated callback, as the first positional argument.
    """

    @wraps(func)
    def new_func(*args: P.args, **kwargs: P.kwargs) -> R:
        ctx = get_current_context(silent=True)
        if ctx is None or (leader := _find_leader(ctx)) is None:
            raise CliqueException('No Leader object found')
        return ctx.invoke(func, leader, *args, **kwargs)

    return new_func


def _partial(func: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Callable[..., Any]:
    return update_wrapper(partial(func, *args, **kwargs), func)


def clone_command(cmd: C, name: str, overrides: dict[str, Any], **attrs: Any) -> C:
    """
    Create a new command based on an existing one, with predefined parameter values.
    Note: Overridden parameters are removed and bound directly to the command callback.
          Consequently, any special handling associated with those parameters no longer applies.
          Attributes such as ``no_args_is_help`` are inherited, pass them explicitly to change them.

    :param name: Name of the new command, underscores are replaced with hyphens.
    :param cmd: Base Click command instance to inherit from.
    :param overrides: Dictionary mapping parameter names to their overridden values.
    :param attrs: Additional keyword attributes overriding attributes of :class:`Command`.
    :return: A new :class:`Command` instance.
    """
    if isinstance(cmd, Group):
        raise CliqueException(f'Groups are not supported: {cmd}')

    if unknown_params := (set(overrides) - {param.name for param in cmd.params if param.expose_value}):
        raise CliqueException(f'Unknown parameters for {cmd}: {", ".join(sorted(unknown_params))}')
    if unknown_attrs := (set(attrs) - _COMMAND_ATTR_NAMES):
        raise CliqueException(f'Unknown attributes for {cmd}: {", ".join(sorted(unknown_attrs))}')

    name = name.lower().replace('_', '-')
    params = [copy(param) for param in cmd.params if param.name not in overrides]
    callback = _partial(cmd.callback, **overrides) if cmd.callback is not None else None
    attrs = {attr: getattr(cmd, attr) for attr in _COMMAND_ATTR_NAMES} | attrs

    return cmd.__class__(name=name, params=params, callback=callback, **attrs)
