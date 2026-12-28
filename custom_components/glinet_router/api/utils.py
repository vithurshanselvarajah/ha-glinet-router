from __future__ import annotations

import re
from typing import Any


def decode_firmware_version(version: str) -> tuple[int, int, int, int]:
    numbers: list[int] = [int(value) for value in re.findall(r"\d+", version)]
    normalized: list[int] = [*numbers, 0, 0, 0, 0][:4]
    return tuple(normalized)  # type: ignore[return-value]


def as_dict(value: Any) -> dict[str, Any]:
    """Coerce an RPC payload to a dict without raising on lists of keys."""
    return dict(value) if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    """Return the payload when it really is a list, otherwise an empty list."""
    return list(value) if isinstance(value, list) else []


def as_dict_list(value: Any) -> list[dict[str, Any]]:
    """Return only the dict entries of a list payload."""
    return [dict(item) for item in as_list(value) if isinstance(item, dict)]


def res_list(value: Any) -> list[dict[str, Any]]:
    """Return the ``res`` array of an RPC payload as a list of dicts."""
    return as_dict_list(as_dict(value).get("res"))



def list_or_res(value: Any) -> list[dict[str, Any]]:
    """Return a bare list payload or its ``res`` array, as dicts."""
    if isinstance(value, list):
        return as_dict_list(value)
    return res_list(value)
