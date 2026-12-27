<div align="center"><img src="https://raw.githubusercontent.com/RC2215/clique/main/docs/_static/clique_logo_2x.png" alt="Clique Logo" width="480"/></div>

# Clique
> An exclusive group. A winning leader.

**Clique** is an extension for [Click](https://click.palletsprojects.com/),
designed for sharing commands across groups and customizing their behavior.

Keep your CLI DRY: define a command once, then reuse it across groups with different messages or clone it with preset parameters.
At its core is the `Leader`, which controls how a group runs, sends messages, and displays progress.

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-MIT-green)](https://github.com/RC2215/clique/blob/main/LICENSE)

## Key Features

Each feature can be adopted independently:

- **Leader Orchestration:** The `Leader` customizes each group's behavior, messaging, and progress notifications.
- **Command Reuse:** `clone_command` creates a new command from an existing one, with preset parameters.
- **Decoupled Progress Reporting:** `progress_generator` labels progress, and commands choose what to display.
- **Flexible Registration:** `add_command` supports command aliases and custom help text in the group's command list.
- **Configurable Logging:** `log_settings` on a group enables colorized logging and a verbosity option.

## Installation

```bash
pip install rc-clique
```

Or install the latest version from GitHub:

```bash
pip install git+https://github.com/RC2215/clique.git
```

The package is imported as `rc_clique`.

Requires Python 3.10+, [Click](https://click.palletsprojects.com/) 8.4+ and [Blinker](https://blinker.readthedocs.io/) 1.9+.

## Usage Example

![Running example.py: the help page, then demo with logs and a progress bar, then clone](https://raw.githubusercontent.com/RC2215/clique/main/docs/_static/demo.gif)

```python
import logging
from time import sleep
from typing import Final

import click

from rc_clique import CliqueGroup, Leader, LogSettings, clone_command, pass_leader
from rc_clique.progress_notification import progress_generator

_logger = logging.getLogger(__name__)

LOG_SETTINGS: Final[LogSettings] = {'default_level': logging.INFO}
TEMPLATES: Final[dict[str, str]] = {'task_completed': 'Done! Everything you need is here $time.'}


def get_package() -> str:
    _logger.debug('Run with -v to see this message...')
    for _ in progress_generator(range(2215), 'example.package_implementation'):
        sleep(0.0001)
    return 'Clique'


@click.command(name='base_name')
@click.option('-q', '--question', help='Help me help you', required=True)
@pass_leader
def command(leader: Leader, question: str) -> None:
    """
    Answer some of your questions about Clique
    """
    with leader.progress_notification('example.package_implementation'):
        package = get_package()
    leader.send_message(key='task_completed', values={'time': 'now'})

    leader.send_message(f'Check the {package} documentation for: "{question}"')


new_command = clone_command(command, 'clone', overrides={'question': 'How do I clone a cmd?'})


@click.group(cls=CliqueGroup, log_settings=LOG_SETTINGS, message_templates=TEMPLATES)
def group() -> None:
    _logger.warning('Colorized logs have just started...')


group.add_command(command, name='demo', aliases=['ex', 'am', 'ple'])
group.add_command(new_command, help_text='Like "command", but with a preset question')


if __name__ == '__main__':
    group()
```

### Custom Leader

A minimal `Leader` override: the same `command` from above, now answering in Slack.

```python
import os
from typing import Any

import requests

SLACK_TEMPLATES: Final[dict[str, str]] = {'task_completed': ':trophy: Great work, team!'}


class SlackLeader(Leader):
    def _echo(self, text: str, **kwargs: Any) -> None:
        webhook_url = os.environ['SLACK_WEBHOOK_URL']
        response = requests.post(webhook_url, json={'text': text}, timeout=10)
        response.raise_for_status()


@click.group(cls=CliqueGroup, leader_class=SlackLeader, message_templates=SLACK_TEMPLATES)
def team() -> None:
    pass


team.add_command(command, name='demo')
```

## License

This project is licensed under the MIT License. See the [LICENSE](https://github.com/RC2215/clique/blob/main/LICENSE) file for details.
