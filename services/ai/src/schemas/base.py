"""Base model for cross-boundary contracts.

Conventions:
- Python attribute names are snake_case; the wire format is camelCase through
  the ``to_camel`` alias generator (``populate_by_name=True`` accepts both
  names when validating).
- Serialization uses aliases by default (``serialize_by_alias=True``), so
  ``model_dump()`` produces the camelCase wire format.
- Dates are ISO-8601 UTC strings (``AwareDatetime``).
- Every top-level response envelope (``ErrorResponse``, ``JobCreated``,
  ``JobStatus``) declares ``schemaVersion`` as a literal string; nested
  components such as ``ErrorBody`` do not. Contract versioning is semantic:
  breaking changes bump the major version, additive changes bump the minor
  version, and editorial changes bump the patch version.
"""

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

SCHEMA_VERSION = "1.0.0"


class ContractModel(BaseModel):
    """Strict base: unknown fields are rejected and aliases are camelCase."""

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        alias_generator=to_camel,
        serialize_by_alias=True,
    )
