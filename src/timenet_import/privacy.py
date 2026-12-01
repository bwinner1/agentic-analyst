"""What may leave the machine: the three privacy levels, applied to everything the model is sent.

- full:   cell values as the file has them.
- masked: values become shapes (digits 'd', letters 'a'/'A': "Belgien 2024" -> "Aaaaaaa dddd"); names of
          columns and sheets, row numbers, counts and formats stay as they are.
- schema: no values or shapes at all.

The Profile (profile.py) and the Dry run feedback (dry_run.py) both render through these helpers.
"""

from __future__ import annotations

import re
from typing import Literal

Privacy = Literal["full", "masked", "schema"]
PRIVACY_LEVELS: tuple[Privacy, ...] = ("full", "masked", "schema")

# "row 12" or "sheet 'Data 1' row 12" at the start of an example: a location, not a value.
LOCATION = re.compile(r"^(?:sheet '[^']*' )?row \d+(?=: |$)")


def shape(text: str) -> str:
    return "".join("d" if ch.isdigit() else ("A" if ch.isupper() else "a") if ch.isalpha() else ch for ch in text)


def mask_example(example: str, privacy: Privacy) -> str | None:
    """An example line of a Dry run issue at a privacy level; None when it must not be sent at all."""
    if privacy == "full":
        return example
    if privacy == "schema":
        return None
    match = LOCATION.match(example)
    if match:
        return match.group(0) + shape(example[match.end():])
    return shape(example)
