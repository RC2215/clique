<div align="center"><img src="https://raw.githubusercontent.com/RC2215/clique/main/docs/_static/clique_logo_2x.png" alt="Clique Logo" width="640"/></div>

# Clique
> An exclusive group. A winning leader.

**Clique** is a modular extension for [Click](https://click.palletsprojects.com/), designed to enable seamless integration and
provide practical features for advanced CLI development.

Clique follows the DRY (Don't Repeat Yourself) principle,
allowing you to define a command once, clone it,
and reuse it across multiple groups with granular control over its execution and output.
At its core is the Leader architecture, which manages each group,
including progress tracking and message formatting.

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-MIT-green)](https://github.com/RC2215/clique/blob/main/LICENSE)

## Table of Contents

- [Key Features](#key-features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Usage Example](#usage-example)
- [License](#license)

## Key Features

- **Decoupled Progress Reporting:** Label-based progress updates enable selective CLI monitoring.
- **Command Reuse:** `clone_command` reuses command definitions across groups with preset parameters.
- **Flexible Registration:** `add_command` supports command aliases and custom help text within the group.
- **Leader Orchestration:** The `Leader` customizes each group's behavior, messaging, and progress notifications.
- **Configurable Logging:** `log_settings` on a group enables colorized logging and a verbosity option.

## Requirements

- Python >= 3.10
- [Click](https://click.palletsprojects.com/) >= 8.4
- [Blinker](https://blinker.readthedocs.io/) >= 1.9

## Installation

The package is imported as `rc_clique`.

### From PyPI

**Using pip:**
```bash
pip install rc-clique
```

**Using Poetry:**
```bash
poetry add rc-clique
```

### From GitHub

**Using pip:**
```bash
pip install git+https://github.com/RC2215/clique.git
```

**Using Poetry:**
```bash
poetry add git+https://github.com/RC2215/clique.git
```

## Usage Example

```python
import logging
from time import sleep
from typing import Final

import click

from rc_clique import CliqueGroup, Leader, LogSettings, clone_command, pass_leader
from rc_clique.progress_notification import progress_generator

_logger = logging.getLogger(__name__)

LOG_SETTINGS: Final[LogSettings] = {'default_level': logging.INFO}
TEMPLATES: Final[dict[str, str]] = {'task_completed': '$time. Everything you need is here.'}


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
    leader.send_message(key='task_completed', values={'time': 'Now'})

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

## License

This project is licensed under the MIT License. See the [LICENSE](https://github.com/RC2215/clique/blob/main/LICENSE) file for details.
