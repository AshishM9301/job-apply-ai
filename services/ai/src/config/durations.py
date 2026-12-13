"""Duration parsing for the AI service configuration.

Accepted forms: a plain integer number of seconds, or an integer with a
one-letter suffix: ``s`` (seconds), ``m`` (minutes), ``h`` (hours), ``d`` (days).

The same semantics are specified for the web service in the environment
contract (``.env.example``); the shared test vectors live in
``tests/test_config_contract.py``.
"""

import re

_DURATION_PATTERN = re.compile(r"^(\d+)([smhd])?$")
_SUFFIX_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

# One year. Documented upper bound for every duration setting.
MAX_DURATION_SECONDS = 366 * 24 * 60 * 60


def parse_duration(value: str | int) -> int:
    """Parse a duration into positive whole seconds.

    Raises ``ValueError`` for zero, negative, malformed, or overflowing
    values. The message never contains the supplied value.
    """
    if isinstance(value, bool):
        raise ValueError("duration must be an integer or a duration string")
    if isinstance(value, int):
        seconds = value
    elif isinstance(value, str):
        match = _DURATION_PATTERN.fullmatch(value.strip())
        if match is None:
            raise ValueError(
                "duration must look like 90s, 30m, 12h, 1d, or an integer number of seconds"
            )
        seconds = int(match.group(1)) * _SUFFIX_SECONDS[match.group(2) or "s"]
    else:
        raise ValueError("duration must be an integer or a duration string")
    if seconds <= 0:
        raise ValueError("duration must be positive")
    if seconds > MAX_DURATION_SECONDS:
        raise ValueError("duration exceeds the maximum of one year")
    return seconds
