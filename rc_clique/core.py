import logging
from collections.abc import Callable, MutableMapping, Sequence
from functools import wraps
from gettext import gettext as _
from os import PathLike
from typing import Any, ParamSpec, TextIO, TypeVar, overload

from click import Command, Context, Group, HelpFormatter, NoSuchCommand, Option, Parameter, get_current_context

from ._logger import set_logger
from ._typing import LogSettings
from .exceptions import CliqueException
from .leader import Leader

_logger = logging.getLogger(__name__)


P = ParamSpec('P')
R = TypeVar('R')
G = TypeVar('G', bound=Group)

_VERBOSITY_KEY = f'{__name__}.verbosity'
_LOGGING_GROUP_KEY = f'{__name__}.logging_group'


class CliqueGroup(Group):
    """
    An exclusive group.

    This class extends the Click's :class:`Group` functionality.

    :param name: Name of the group command.
    :param commands: Dictionary or list of :class:`Command` objects.
    :param leader_class: :class:`Leader` class name that manages this group.
    :param message_templates: Dictionary mapping a string key to a string template, passing to the :class:`Leader`.
    :param log_settings: Dictionary for setting a logger.
                         Keys: default_level (Required), stream, file_path, option_names.
                         Note: Configures the root logger.
                               Only one group with log settings may run in a single invocation.
    :param attrs: Additional keyword attributes overriding attributes of :class:`Group`.
    """

    callback: Callable[..., Any] | None
    group_class: type[Group] | type[type] | None = type

    def __init__(
        self,
        name: str | None = None,
        commands: MutableMapping[str, Command] | Sequence[Command] | None = None,
        leader_class: type[Leader] = Leader,
        message_templates: dict[str, str] | None = None,
        log_settings: LogSettings | None = None,
        **attrs: Any,
    ) -> None:
        if not isinstance(leader_class, type) or not issubclass(leader_class, Leader):
            raise CliqueException(f'{leader_class=} must be a subclass of {Leader}')
        self._leader = leader_class(message_templates)
        leader_attrs = self._leader.attrs
        if conflicting_attrs := (set(attrs) & set(leader_attrs)):
            raise CliqueException(f'Conflicting attributes with {leader_class}: {", ".join(sorted(conflicting_attrs))}')

        self._aliases: dict[str, str] = {}
        self._commands_names: dict[str, list[str]] = {}
        self._commands_help: dict[str, str] = {}

        super().__init__(name, commands, **attrs, **leader_attrs)
        if isinstance(commands, Sequence) and len(self.commands) < len(commands):
            raise CliqueException('Conflicting names detected in the provided commands')

        if log_settings is not None:
            self._set_logger(**log_settings)

    def _set_logger(
        self,
        default_level: int | None = None,
        stream: TextIO | None = None,
        file_path: str | PathLike[str] | None = None,
        option_names: Sequence[str] | None = None,
    ) -> None:
        if default_level is None or self.callback is None:
            raise CliqueException('Missing default level or group callback for logger setting')
        if option_names is None:
            option_names = ('-v', '--verbose')
        elif isinstance(option_names, str):
            option_names = (option_names,)

        def wrapper(callback: Callable[P, R]) -> Callable[P, R]:
            @wraps(callback)
            def callback_wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
                ctx = get_current_context()
                group = ctx.command
                logging_group = ctx.meta.setdefault(_LOGGING_GROUP_KEY, group)
                if logging_group is not group:
                    raise CliqueException(f'Log settings of {group.name!r} conflict with {logging_group.name!r}')

                verbosity = ctx.meta.get(_VERBOSITY_KEY, 0) * 10
                level = max(default_level - verbosity, logging.NOTSET)
                set_logger(level, stream, file_path)
                return callback(*args, **kwargs)

            return callback_wrapper

        def store_verbosity(ctx: Context, _param: Parameter, value: int) -> None:
            ctx.meta[_VERBOSITY_KEY] = value

        verbose_option = Option(
            [*option_names, 'clique_verbose'],
            count=True,
            expose_value=False,
            callback=store_verbosity,
            help='Increase log verbosity',
        )
        self.params = [*self.params, verbose_option]
        self.callback = wrapper(self.callback)

    def add_command(
        self,
        cmd: Command,
        name: str | None = None,
        help_text: str | None = None,
        aliases: Sequence[str] | None = None,
    ) -> None:
        """
        Register a :class:`Command` with the group.

        :param cmd: Command instance to register with the group.
        :param name: Overrides the default command's name.
        :param help_text: Overrides the command's help text in the group's command list.
        :param aliases: Alternative names that can be used to invoke the command.
        """
        name = name or cmd.name
        aliases = [aliases] if isinstance(aliases, str) else aliases or []
        for cmd_name in (name, *aliases):
            if cmd_name in self.commands or cmd_name in self._aliases:
                raise CliqueException(f'A command named {cmd_name!r} already exists')

        super().add_command(cmd, name)
        assert name is not None

        if help_text is not None:
            self._commands_help[name] = help_text

        self._aliases.update(dict.fromkeys(aliases, name))
        self._commands_names[name] = sorted(aliases)

    @overload
    def group(self, func: Callable[..., Any], /) -> 'CliqueGroup': ...

    @overload
    def group(self, *args: Any, cls: type[G], **kwargs: Any) -> Callable[[Callable[..., Any]], G]: ...

    @overload
    def group(self, *args: Any, **kwargs: Any) -> Callable[[Callable[..., Any]], 'CliqueGroup']: ...

    def group(self, *args: Any, **kwargs: Any) -> Any:
        return super().group(*args, **kwargs)

    def get_command(self, ctx: Context, cmd_name: str) -> Command | None:
        cmd_name = self._aliases.get(cmd_name, cmd_name)
        return super().get_command(ctx, cmd_name)

    def resolve_command(self, ctx: Context, args: list[str]) -> tuple[str | None, Command | None, list[str]]:
        try:
            cmd_name, cmd, args = super().resolve_command(ctx, args)
        except NoSuchCommand as e:
            possibilities = [
                name
                for name in (*self.commands, *self._aliases)
                if (candidate := self.get_command(ctx, name)) is not None and not candidate.hidden
            ]
            raise NoSuchCommand(e.command_name, possibilities=possibilities, ctx=ctx) from None
        if cmd_name is not None:
            cmd_name = self._aliases.get(cmd_name, cmd_name)
        return cmd_name, cmd, args

    def format_commands(self, ctx: Context, formatter: HelpFormatter) -> None:
        commands = []
        for subcommand in self.list_commands(ctx):
            cmd = self.get_command(ctx, subcommand)
            if cmd is None or cmd.hidden:
                continue
            commands.append((subcommand, cmd))

        if commands:
            limit = formatter.width - 6 - max(len(cmd[0]) for cmd in commands)

            rows = []
            for subcommand, cmd in commands:
                if (cmd_help := self._commands_help.get(subcommand)) is None:
                    cmd_help = cmd.get_short_help_str(limit)
                if aliases := self._commands_names.get(subcommand):
                    subcommand = f'{subcommand} ({", ".join(aliases)})'  # noqa: PLW2901
                rows.append((subcommand, cmd_help))

            if rows:
                with formatter.section(_('Commands')):
                    formatter.write_dl(rows)

    def invoke(self, ctx: Context) -> Any:
        with ctx.scope(cleanup=False):
            return self._leader.invoke(group_invoke=super().invoke)
