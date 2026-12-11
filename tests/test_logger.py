import codecs
import io
import logging
import sys

import click
import pytest

from rc_clique import CliqueException, CliqueGroup
from rc_clique._logger import BaseFormatter, ColoredStreamFormatter, isatty, set_logger


class TTYStream(io.StringIO):
    def isatty(self):
        return True


class BrokenStream(io.StringIO):
    def isatty(self):
        raise ValueError('I/O operation on closed file')


@pytest.fixture(autouse=True)
def root_logger():
    """Restore the root logger's level and handlers after each test."""
    logger = logging.getLogger()
    original_level = logger.level
    original_handlers = list(logger.handlers)
    logger.preexisting_handlers = original_handlers
    yield logger
    del logger.preexisting_handlers
    for handler in list(logger.handlers):
        if handler not in original_handlers:
            logger.removeHandler(handler)
            handler.close()
    logger.setLevel(original_level)


def added_handlers(logger, kind=logging.StreamHandler):
    """Handlers of exactly ``kind`` added during the test (pytest installs its own subclasses on the root)."""
    return [h for h in logger.handlers if type(h) is kind and h not in logger.preexisting_handlers]


def make_record(level=logging.INFO, msg='hello'):
    return logging.LogRecord('clique.test', level, __file__, 42, msg, None, None, func='do_it')


# isatty


@pytest.mark.parametrize('stream, expected', [(TTYStream(), True), (io.StringIO(), False), (BrokenStream(), False)])
def test_isatty(stream, expected):
    assert isatty(stream) is expected


# Formatters


def test_base_formatter_default_format():
    formatter = BaseFormatter()
    assert formatter._fmt == BaseFormatter.default_record_format

    output = formatter.format(make_record())
    assert output.endswith(' | INFO | clique.test.do_it:42 | hello')


def test_base_formatter_msec_format():
    record = make_record()
    record.created = 0
    record.msecs = 7
    output = BaseFormatter().format(record)
    timestamp = output.split(' | ')[0]
    assert timestamp.endswith('.007')


def test_base_formatter_custom_format():
    formatter = BaseFormatter('%(levelname)s:%(message)s')
    assert formatter.format(make_record(logging.WARNING, 'careful')) == 'WARNING:careful'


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
def test_colored_formatter_wraps_with_level_color(level, color):
    formatter = ColoredStreamFormatter('%(message)s')
    assert formatter.format(make_record(level, 'msg')) == f'{color}msg{ColoredStreamFormatter.RESET}'


def test_colored_formatter_unknown_level_has_no_color():
    formatter = ColoredStreamFormatter('%(message)s')
    assert formatter.format(make_record(25, 'msg')) == f'msg{ColoredStreamFormatter.RESET}'


def test_colored_formatter_uses_default_format():
    output = ColoredStreamFormatter().format(make_record())
    assert ' | INFO | clique.test.do_it:42 | hello' in output


# set_logger


@pytest.mark.parametrize('level', [logging.DEBUG, logging.INFO, logging.ERROR])
def test_set_logger_sets_levels(root_logger, level):
    set_logger(level, io.StringIO())
    assert root_logger.level == level
    (handler,) = added_handlers(root_logger)
    assert handler.level == level


def test_set_logger_plain_stream(root_logger):
    stream = io.StringIO()
    set_logger(logging.INFO, stream)

    (handler,) = added_handlers(root_logger)
    assert handler.stream is stream
    assert type(handler.formatter) is BaseFormatter

    logging.getLogger('clique.test').info('plain message')
    output = stream.getvalue()
    assert '| INFO | clique.test.test_set_logger_plain_stream:' in output
    assert output.rstrip('\n').endswith('| plain message')
    assert '\x1b[' not in output


def test_set_logger_tty_stream(root_logger):
    stream = TTYStream()
    set_logger(logging.INFO, stream)

    (handler,) = added_handlers(root_logger)
    assert type(handler.formatter) is ColoredStreamFormatter

    logging.getLogger('clique.test').warning('colored message')
    output = stream.getvalue()
    assert output.startswith(ColoredStreamFormatter.YELLOW)
    assert f'colored message{ColoredStreamFormatter.RESET}' in output


def test_set_logger_defaults_to_stderr(root_logger, monkeypatch):
    fake_stderr = io.StringIO()
    monkeypatch.setattr(sys, 'stderr', fake_stderr)
    set_logger(logging.INFO)

    (handler,) = added_handlers(root_logger)
    assert handler.stream is fake_stderr


def test_set_logger_default_stderr_tty_is_colored(root_logger, monkeypatch):
    monkeypatch.setattr(sys, 'stderr', TTYStream())
    set_logger(logging.INFO)

    (handler,) = added_handlers(root_logger)
    assert type(handler.formatter) is ColoredStreamFormatter


def test_set_logger_filters_below_level(root_logger):
    stream = io.StringIO()
    set_logger(logging.WARNING, stream)

    logger = logging.getLogger('clique.test')
    logger.info('hidden')
    logger.warning('shown')
    assert 'hidden' not in stream.getvalue()
    assert 'shown' in stream.getvalue()


def test_set_logger_without_file_adds_single_handler(root_logger):
    set_logger(logging.INFO, io.StringIO())
    assert added_handlers(root_logger, logging.FileHandler) == []


@pytest.mark.parametrize('as_str', [True, False])
def test_set_logger_with_file(root_logger, tmp_path, as_str):
    log_file = tmp_path / 'app.log'
    log_file.write_text('existing line\n', encoding='utf-8')
    stream = TTYStream()
    set_logger(logging.DEBUG, stream, str(log_file) if as_str else log_file)

    (file_handler,) = added_handlers(root_logger, logging.FileHandler)
    assert file_handler.level == logging.DEBUG
    assert type(file_handler.formatter) is BaseFormatter
    assert codecs.lookup(file_handler.encoding).name == 'utf-8'  # not the locale's encoding

    logging.getLogger('clique.test').debug('to file — ünïcode')
    file_handler.flush()

    content = log_file.read_text(encoding='utf-8')
    assert content.startswith('existing line\n')  # append mode
    assert 'to file — ünïcode' in content
    assert '\x1b[' not in content  # file output is never colored
    assert ColoredStreamFormatter.GREY in stream.getvalue()


def test_set_logger_empty_file_path_is_ignored(root_logger):
    set_logger(logging.INFO, io.StringIO(), '')
    assert added_handlers(root_logger, logging.FileHandler) == []


# CliqueGroup log_settings


def make_group(**log_settings):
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
        make_group(stream=io.StringIO())


def test_log_settings_missing_callback():
    with pytest.raises(CliqueException, match='Missing default level or group callback'):
        CliqueGroup('group', log_settings={'default_level': logging.INFO})


def test_log_settings_adds_verbose_option():
    group = make_group(default_level=logging.WARNING, stream=io.StringIO())
    (option,) = [p for p in group.params if p.name == 'verbose']
    assert option.opts == ['-v', '--verbose']
    assert option.count is True


def test_verbose_option_help(runner):
    group = make_group(default_level=logging.WARNING, stream=io.StringIO())

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert '-v, --verbose  Increase log verbosity\n' in result.output


def test_no_log_settings_no_verbose_option():
    @click.group(cls=CliqueGroup)
    def group():
        pass

    assert not any(p.name == 'verbose' for p in group.params)


def test_logger_not_configured_until_invoked(root_logger):
    before = list(root_logger.handlers)
    make_group(default_level=logging.WARNING, stream=io.StringIO())
    assert root_logger.handlers == before


@pytest.mark.parametrize(
    'args, expected_level',
    [
        ([], logging.WARNING),
        (['-v'], logging.INFO),
        (['--verbose'], logging.INFO),
        (['-vv'], logging.DEBUG),
        (['-vvv'], logging.NOTSET),
        (['-vvvvvv'], logging.NOTSET),
    ],
)
def test_verbosity_lowers_level(runner, root_logger, args, expected_level):
    group = make_group(default_level=logging.WARNING, stream=io.StringIO())
    result = runner.invoke(group, [*args, 'run'])
    assert result.exit_code == 0, result.output
    assert root_logger.level == expected_level


@pytest.mark.parametrize(
    'args, shown, hidden',
    [
        ([], ['warning msg'], ['info msg', 'debug msg']),
        (['-v'], ['warning msg', 'info msg'], ['debug msg']),
        (['-vv'], ['warning msg', 'info msg', 'debug msg'], []),
    ],
)
def test_verbosity_controls_output(runner, args, shown, hidden):
    stream = io.StringIO()
    group = make_group(default_level=logging.WARNING, stream=stream)
    result = runner.invoke(group, [*args, 'run'])
    assert result.exit_code == 0, result.output

    output = stream.getvalue()
    for msg in shown:
        assert msg in output
    for msg in hidden:
        assert msg not in output


def test_log_settings_file_path(runner, root_logger, tmp_path):
    log_file = tmp_path / 'cli.log'
    group = make_group(default_level=logging.INFO, stream=io.StringIO(), file_path=log_file)
    result = runner.invoke(group, ['run'])
    assert result.exit_code == 0, result.output

    for handler in root_logger.handlers:
        handler.flush()
    content = log_file.read_text(encoding='utf-8')
    assert 'info msg' in content
    assert 'debug msg' not in content


def test_group_callback_still_runs(runner):
    calls = []

    @click.group(cls=CliqueGroup, log_settings={'default_level': logging.INFO, 'stream': io.StringIO()})
    @click.option('--name', default='x')
    def group(name):
        calls.append(name)

    @group.command()
    def run():
        pass

    result = runner.invoke(group, ['-v', '--name', 'leader', 'run'])
    assert result.exit_code == 0, result.output
    assert calls == ['leader']
