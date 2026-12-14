"""Versioned, injection-safe prompt assembly (T-018).

Importing this package performs no I/O and imports no provider.
"""

from prompts.assemble import assemble, generate_data_token, neutralize
from prompts.registry import get, list_entries

__all__ = ["assemble", "generate_data_token", "get", "list_entries", "neutralize"]
