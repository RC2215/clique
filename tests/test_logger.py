import codecs
import io
import logging
import re
import sys

import click
import pytest

from rc_clique import CliqueException, CliqueGroup
from rc_clique._logger import ColoredStreamFormatter, set_logger

# REVIEW: the `root_logger` fixture moved to conftest.py; this line keeps it applied to every test in this file.
pytestmark = pytest.mark.usefixtures('root_logger')


class TTYStream(io.StringIO):
    def isatty(self):
        return True


class BrokenStream(io.StringIO):
    def isatty(self):
        raise ValueError('I/O operation on closed file')


# REVIEW: removed the `added_handlers(logger, kind)` and `make_record` helpers: the first is now a conftest fixture,
#         the second is no longer needed since the formatters are tested through `set_logger`.


# --- set_logger ---


# REVIEW: removed test_isatty; replaced by test_set_logger_broken_isatty (same behaviour, through `set_logger`).
# REVIEW: removed the direct formatter tests:
#         - test_base_formatter_default_format (read the private `_fmt`) and test_base_formatter_msec_format:
#           replaced by the full-line regex in test_set_logger_plain_stream;
#         - test_base_formatter_custom_format and test_colored_formatter_unknown_level_has_no_color:
#           a custom format and custom levels are not in the spec;
#         - test_colored_formatter_uses_default_format: duplicate;
#         - test_colored_formatter_wraps_with_level_color: replaced by test_set_logger_tty_colors.


@pytest.mark.parametrize('level', [logging.DEBUG, logging.INFO, logging.ERROR])
def test_set_logger_sets_levels(root_logger, added_handlers, level):
    set_logger(level, io.StringIO())
    assert root_logger.level == level
    (handler,) = added_handlers()
    assert handler.level == level


# REVIEW: the whole record is now checked with one regex (format, '.' before the msec, function and message), in place
#         of the two removed BaseFormatter tests; dropped the assert on the formatter class (implementation detail).
def test_set_logger_plain_stream(added_handlers):
    stream = io.StringIO()
    set_logger(logging.INFO, stream)

    (handler,) = added_handlers()
    assert handler.stream is stream

    logging.getLogger('clique.test').info('plain message')
    assert re.fullmatch(
        r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} \| INFO \| clique\.test\.test_set_logger_plain_stream:\d+ \| '
        r'plain message\n',
        stream.getvalue(),
    )


# REVIEW: replaces test_set_logger_tty_stream (WARNING only) and test_colored_formatter_wraps_with_level_color
#         (called the formatter directly): every level, through `set_logger`.
@pytest.mark.parametrize(
    'level, color',
    [
        (logging.DEBUG, ColoredStreamFormatter.GREY),
        (logging.INFO, ColoredStreamFormatter.DEFAULT),
        (logging.WARNING, ColoredStreamFormatter.YELLOW),
        (logging.ERROR, ColoredStreamFormatter.RED),
        (logging.CRITICAL, ColoredStreamFormatter.BOLD_RED),
    ],
)
def test_set_logger_tty_colors(level, color):
    stream = TTYStream()
    set_logger(logging.DEBUG, stream)

    logging.getLogger('clique.test').log(level, 'colored message')
    output = stream.getvalue()
    assert output.startswith(color)
    assert output.endswith(f'colored message{ColoredStreamFormatter.RESET}\n')


# REVIEW: new, replaces test_isatty: a stream whose `isatty()` raises is not a TTY, so no colours.
def test_set_logger_broken_isatty():
    stream = BrokenStream()
    set_logger(logging.INFO, stream)

    logging.getLogger('clique.test').warning('plain message')
    assert 'plain message' in stream.getvalue()
    assert '\x1b[' not in stream.getvalue()


# REVIEW: merged test_set_logger_defaults_to_stderr and test_set_logger_default_stderr_tty_is_colored (removed);
#         checks the logged output instead of the handler's stream and formatter class.
@pytest.mark.parametrize('stderr, colored', [(io.StringIO(), False), (TTYStream(), True)])
def test_set_logger_defaults_to_stderr(monkeypatch, stderr, colored):
    monkeypatch.setattr(sys, 'stderr', stderr)
    set_logger(logging.INFO)

    logging.getLogger('clique.test').warning('to stderr')
    assert 'to stderr' in stderr.getvalue()
    assert ('\x1b[' in stderr.getvalue()) is colored


# REVIEW: removed test_set_logger_filters_below_level: the handler level is checked by test_set_logger_sets_levels,
#         and filtering by level by test_verbosity below.


# REVIEW: merged test_set_logger_without_file_adds_single_handler and test_set_logger_empty_file_path_is_ignored.
@pytest.mark.parametrize('file_path', [None, ''])
def test_set_logger_without_file(added_handlers, file_path):
    set_logger(logging.INFO, io.StringIO(), file_path)
    assert added_handlers(logging.FileHandler) == []


# REVIEW: dropped the assert on the formatter class: "the file is never coloured" is checked on the content.
@pytest.mark.parametrize('as_str', [True, False])
def test_set_logger_with_file(added_handlers, tmp_path, as_str):
    log_file = tmp_path / 'app.log'
    log_file.write_text('existing line\n', encoding='utf-8')
    stream = TTYStream()
    set_logger(logging.DEBUG, stream, str(log_file) if as_str else log_file)

    (file_handler,) = added_handlers(logging.FileHandler)
    assert file_handler.level == logging.DEBUG
    assert codecs.lookup(file_handler.encoding).name == 'utf-8'  # not the locale's encoding

    logging.getLogger('clique.test').debug('to file — ünïcode')
    file_handler.flush()

    content = log_file.read_text(encoding='utf-8')
    assert content.startswith('existing line\n')  # append mode
    assert 'to file — ünïcode' in content
    assert '\x1b[' not in content  # file output is never colored
    assert ColoredStreamFormatter.GREY in stream.getvalue()


# --- CliqueGroup log_settings ---


# REVIEW: renamed from `make_group`, which is now a conftest fixture with another signature.
def make_logged_group(**log_settings):
    @click.group(cls=CliqueGroup, log_settings=log_settings)
    def group():
        pass

    @group.command()
    def run():
        logger = logging.getLogger('clique.cmd')
        logger.debug('debug msg')
        logger.info('info msg')
        logger.warning('warning msg')

    return group


def test_log_settings_missing_default_level():
    with pytest.raises(CliqueException, match='Missing default level or group callback'):
        make_logged_group(stream=io.StringIO())


def test_log_settings_missing_callback():
    with pytest.raises(CliqueException, match='Missing default level or group callback'):
        CliqueGroup('group', log_settings={'default_level': logging.INFO})


# REVIEW: merged with test_log_settings_adds_verbose_option (removed), which inspected `group.params`;
#         the flag works as a counter in test_verbosity (`-vv`).
def test_verbose_option_help(runner):
    group = make_logged_group(default_level=logging.WARNING, stream=io.StringIO())

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert '-v, --verbose  Increase log verbosity\n' in result.output


# REVIEW: checked through `--help` instead of `group.params`.
def test_no_log_settings_no_verbose_option(runner, group):
    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert '--verbose' not in result.output


# REVIEW: added the spec item "--help exits before the callback runs, so it does not configure logging".
def test_logger_not_configured_until_invoked(runner, root_logger):
    handlers = list(root_logger.handlers)
    group = make_logged_group(default_level=logging.WARNING, stream=io.StringIO())
    assert root_logger.handlers == handlers

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert root_logger.handlers == handlers


ALL = ['warning msg', 'info msg', 'debug msg']


# REVIEW: merged test_verbosity_lowers_level and test_verbosity_controls_output (removed): same invocations,
#         checks both the root level and the messages shown.
@pytest.mark.parametrize(
    'args, level, shown',
    [
        ([], logging.WARNING, ['warning msg']),
        (['-v'], logging.INFO, ['warning msg', 'info msg']),
        (['--verbose'], logging.INFO, ['warning msg', 'info msg']),
        (['-vv'], logging.DEBUG, ALL),
        (['-vvv'], logging.NOTSET, ALL),
        (['-vvvvvv'], logging.NOTSET, ALL),
    ],
)
def test_verbosity(runner, root_logger, args, level, shown):
    stream = io.StringIO()
    group = make_logged_group(default_level=logging.WARNING, stream=stream)

    result = runner.invoke(group, [*args, 'run'])
    assert result.exit_code == 0, result.output
    assert root_logger.level == level

    output = stream.getvalue()
    for msg in ALL:
        assert (msg in output) is (msg in shown)


def test_log_settings_file_path(runner, root_logger, tmp_path):
    log_file = tmp_path / 'cli.log'
    group = make_logged_group(default_level=logging.INFO, stream=io.StringIO(), file_path=log_file)
    result = runner.invoke(group, ['run'])
    assert result.exit_code == 0, result.output

    for handler in root_logger.handlers:
        handler.flush()
    content = log_file.read_text(encoding='utf-8')
    assert 'info msg' in content
    assert 'debug msg' not in content


# REVIEW: renamed from test_group_callback_still_runs and extended with the spec item "the root logger is configured
#         before the group body": the body records the level; `default_level=INFO` with `-v` gives DEBUG
#         (the spec's own example).
def test_logger_configured_before_group_body(runner, root_logger):
    calls = []

    @click.group(cls=CliqueGroup, log_settings={'default_level': logging.INFO, 'stream': io.StringIO()})
    @click.option('--name', default='x')
    def group(name):
        calls.append((name, root_logger.level))

    @group.command()
    def run():
        pass

    result = runner.invoke(group, ['-v', '--name', 'leader', 'run'])
    assert result.exit_code == 0, result.output
    assert calls == [('leader', logging.DEBUG)]
