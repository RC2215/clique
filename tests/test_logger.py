import io
import logging
import re

import click
import pytest

from rc_clique import CliqueException, CliqueGroup, pass_leader
from rc_clique._logger import set_logger


class TTYStream(io.StringIO):
    def isatty(self):
        return True


class BrokenStream(io.StringIO):
    def isatty(self):
        raise ValueError('I/O operation on closed file')


@pytest.fixture
def log_file(tmp_path):
    return tmp_path / 'clique_test.log'


@pytest.fixture
def stream():
    return io.StringIO()


@pytest.fixture
def tty_stream():
    return TTYStream()


@pytest.fixture
def broken_stream():
    return BrokenStream()


def test_set_logger_level(log_file, stream):
    set_logger(logging.INFO, stream, log_file)

    logger = logging.getLogger('clique.test')
    debug_text = 'My hidden doubts'
    info_text = 'My public progress'
    logger.debug(debug_text)
    logger.info(info_text)

    for output in (stream.getvalue(), log_file.read_text(encoding='utf-8')):
        assert debug_text not in output
        assert info_text in output


def test_set_logger_handler_level(log_file, stream):
    set_logger(logging.INFO, stream, log_file)

    logger = logging.getLogger('clique.test.handler')
    logger.setLevel(logging.DEBUG)
    debug_text = 'My hidden doubts'
    logger.debug(debug_text)
    logger.setLevel(logging.NOTSET)

    assert stream.getvalue() == ''
    assert log_file.read_text(encoding='utf-8') == ''


def test_set_logger_record_format(log_file, stream):
    set_logger(logging.INFO, stream, log_file)

    logger = logging.getLogger('clique.test')
    info_text = 'My vision'
    logger.info(info_text)
    output = stream.getvalue()
    assert output == log_file.read_text(encoding='utf-8')

    timestamp, level, location, message = output.split(' | ')
    assert re.fullmatch(r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}', timestamp)
    assert level == 'INFO'
    assert re.fullmatch(r'clique\.test\.test_set_logger_record_format:\d+', location)
    assert message == f'{info_text}\n'


@pytest.mark.parametrize(
    'level, color',
    [
        (logging.DEBUG, '\x1b[90m'),
        (logging.INFO, '\x1b[39m'),
        (logging.WARNING, '\x1b[33m'),
        (logging.ERROR, '\x1b[31m'),
        (logging.CRITICAL, '\x1b[31;1m'),
    ],
)
def test_set_logger_tty_colors(monkeypatch, tty_stream, level, color):
    monkeypatch.delenv('NO_COLOR', raising=False)
    set_logger(logging.DEBUG, tty_stream)

    logger = logging.getLogger('clique.test')
    log_text = 'My colorized vision'
    logger.log(level, log_text)
    output = tty_stream.getvalue()
    assert output.startswith(color)
    assert output.endswith(f'{log_text}\x1b[0m\n')


@pytest.mark.parametrize('no_color, is_colorized', [('1', False), ('0', False), ('', True)])
def test_set_logger_no_color(monkeypatch, tty_stream, no_color, is_colorized):
    monkeypatch.setenv('NO_COLOR', no_color)
    set_logger(logging.INFO, tty_stream)

    logger = logging.getLogger('clique.test')
    info_text = 'My black-and-white vision'
    logger.info(info_text)
    output = tty_stream.getvalue()
    assert info_text in output
    assert ('\x1b[' in output) == is_colorized


def test_set_logger_broken_isatty(broken_stream):
    set_logger(logging.INFO, broken_stream)

    logger = logging.getLogger('clique.test')
    warning_text = 'My uncolorized failure'
    logger.warning(warning_text)
    assert warning_text in broken_stream.getvalue()
    assert '\x1b[' not in broken_stream.getvalue()


def test_set_logger_file_output(log_file, tty_stream):
    existing_text = 'My previous vision\n'
    log_file.write_text(existing_text, encoding='utf-8')
    set_logger(logging.DEBUG, tty_stream, log_file)

    logger = logging.getLogger('clique.test')
    debug_text = 'My ünïcode vision — in the file'
    logger.debug(debug_text)

    content = log_file.read_text(encoding='utf-8')
    assert content.startswith(existing_text)
    assert debug_text in content
    assert '\x1b[' not in content


def test_set_logger_str_file_path(log_file, stream):
    set_logger(logging.INFO, stream, str(log_file))

    logger = logging.getLogger('clique.test')
    info_text = 'My documented vision'
    logger.info(info_text)

    assert stream.getvalue().count(info_text) == 1
    assert log_file.read_text(encoding='utf-8').count(info_text) == 1


def test_set_logger_empty_file_path(stream):
    set_logger(logging.INFO, stream, '')

    logger = logging.getLogger('clique.test')
    info_text = 'My undocumented vision'
    logger.info(info_text)

    assert info_text in stream.getvalue()


def test_set_logger_missing_folder(log_file, stream):
    file_path = log_file.parent / 'missing_folder' / log_file.name

    with pytest.raises(click.FileError, match='No such file or directory') as error:
        set_logger(logging.INFO, stream, file_path)

    assert error.value.filename == str(file_path)


def test_group_help_with_log_settings(runner, log_file):
    @click.group(cls=CliqueGroup, log_settings={'default_level': logging.WARNING, 'file_path': log_file})
    def group():
        pass

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert '-v, --verbose  Increase log verbosity\n' in result.output
    assert not log_file.exists()


def test_group_help_without_log_settings(runner, group):
    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert '--verbose' not in result.output


def test_log_settings_missing_default_level_or_callback():
    error = 'Missing default level or group callback'

    with pytest.raises(CliqueException, match=error):

        @click.group(cls=CliqueGroup, log_settings={})
        def group():
            pass

    with pytest.raises(CliqueException, match=error):
        CliqueGroup('group', log_settings={'default_level': logging.INFO})


@pytest.mark.parametrize(
    'args, level',
    [
        ([], logging.WARNING),
        (['-v'], logging.INFO),
        (['--verbose'], logging.INFO),
        (['-vv'], logging.DEBUG),
        (['-vvv'], logging.NOTSET),
        (['-vvvvvv'], logging.NOTSET),
    ],
)
def test_verbosity(runner, stream, args, level):
    @click.group(cls=CliqueGroup, log_settings={'default_level': logging.WARNING, 'stream': stream})
    def group():
        pass

    @group.command()
    def run():
        pass

    result = runner.invoke(group, [*args, 'run'])
    assert result.exit_code == 0
    assert logging.getLogger().level == level


def test_log_settings_option_names_string(runner, stream):
    settings = {'default_level': logging.WARNING, 'stream': stream, 'option_names': '--loud'}

    @click.group(cls=CliqueGroup, log_settings=settings)
    def group():
        pass

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert '--loud  Increase log verbosity\n' in result.output


def test_log_settings_option_names(runner, stream):
    settings = {'default_level': logging.WARNING, 'stream': stream, 'option_names': ('-l', '--loud')}

    @click.group(cls=CliqueGroup, log_settings=settings)
    @click.option('--verbose', is_flag=True)
    def group(verbose):
        click.echo(f'{verbose} {logging.getLogger().level}')

    @group.command()
    def run():
        pass

    result = runner.invoke(group, ['--help'])
    assert result.exit_code == 0
    assert '-l, --loud  Increase log verbosity\n' in result.output

    result = runner.invoke(group, ['-ll', '--verbose', 'run'])
    assert result.exit_code == 0
    assert result.output == f'True {logging.DEBUG}\n'


@pytest.mark.parametrize('with_file', [False, True])
@pytest.mark.parametrize('with_stream', [False, True])
def test_log_settings_stream_and_file(runner, log_file, stream, with_stream, with_file):
    warning_text = 'My escalated concern'
    settings = {'default_level': logging.WARNING}
    if with_stream:
        settings['stream'] = stream
    if with_file:
        settings['file_path'] = log_file

    @click.group(cls=CliqueGroup, log_settings=settings)
    def group():
        pass

    @group.command()
    def escalate():
        logger = logging.getLogger('clique.cmd')
        logger.warning(warning_text)

    result = runner.invoke(group, ['escalate'])
    assert result.exit_code == 0

    if with_stream:
        assert warning_text in stream.getvalue()
        assert result.stderr == ''
    else:
        assert warning_text in result.stderr

    assert log_file.exists() is with_file
    if with_file:
        assert warning_text in log_file.read_text(encoding='utf-8')


def test_log_settings_repeated_invocations(runner, log_file, stream):
    warning_text = 'My recurring concern'
    settings = {'default_level': logging.WARNING, 'stream': stream, 'file_path': log_file}

    @click.group(cls=CliqueGroup, log_settings=settings)
    def group():
        pass

    @group.command()
    def repeat():
        logger = logging.getLogger('clique.cmd')
        logger.warning(warning_text)

    for _ in range(3):
        result = runner.invoke(group, ['repeat'])
        assert result.exit_code == 0

    assert stream.getvalue().count(warning_text) == 3
    assert log_file.read_text(encoding='utf-8').count(warning_text) == 3


def test_log_settings_with_pass_context_and_pass_leader(runner, stream):
    @click.group(cls=CliqueGroup, log_settings={'default_level': logging.INFO, 'stream': stream})
    @click.option('--hours', default='12-13')
    @click.pass_context
    @pass_leader
    def group(leader, ctx, hours):
        click.echo(f'{type(leader).__name__} {ctx.info_name} {hours} {logging.getLogger().level}')

    @group.command()
    def lunch():
        pass

    result = runner.invoke(group, ['-v', '--hours', '12-15', 'lunch'])
    assert result.exit_code == 0
    assert result.output == f'Leader group 12-15 {logging.DEBUG}\n'


def test_log_settings_result_callback(runner, stream):
    @click.group(cls=CliqueGroup, log_settings={'default_level': logging.WARNING, 'stream': stream})
    @click.option('--team')
    def group(team):
        pass

    @group.result_callback()
    def report(summary, team):
        click.echo(f'{team}: {summary}')

    @group.command()
    def summarize():
        return 'on track'

    result = runner.invoke(group, ['-v', '--team', 'platform', 'summarize'])
    assert result.exit_code == 0
    assert result.output == 'platform: on track\n'


def test_log_settings_nested_groups_conflict(runner, stream):
    settings = {'default_level': logging.WARNING, 'stream': stream}

    @click.group(cls=CliqueGroup, log_settings=settings)
    def company():
        pass

    @company.group(log_settings=settings)
    def department():
        pass

    @department.command()
    def hire():
        pass

    result = runner.invoke(company, ['department', 'hire'])
    assert result.exit_code == 1
    assert result.output == "Error: Log settings of 'department' conflict with 'company'\n"


def test_log_settings_group_invoked_again(runner, stream):
    settings = {'default_level': logging.WARNING, 'stream': stream}

    @click.group(cls=CliqueGroup, invoke_without_command=True, log_settings=settings)
    def project():
        click.echo(f'Project status {logging.getLogger().level}')

    @project.command()
    @click.pass_context
    def deliver(ctx):
        click.echo('Delivered')
        ctx.invoke(project)

    result = runner.invoke(project, ['-v', 'deliver'])
    assert result.exit_code == 0
    assert result.output == f'Project status {logging.INFO}\nDelivered\nProject status {logging.INFO}\n'
