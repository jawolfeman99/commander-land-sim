"""Saves values as JSON and reads them back as the types they were.

JSON knows text, numbers, lists and objects with text for keys. A spell curve
{2: 15} comes back from it as {"2": 15}, a pair (0.1, 0.2) as a list and a
date as text. restore() goes by the value's type to put each back, so a page
drawn from saved numbers is the very page drawn from fresh ones. Saved data
that doesn't fit its type (it's from an older version of the simulator, say)
raises MisfitError, which says where. So does loads() for a file that's
damaged in a way Python's own reader lets by.

Typical use:

    text = typed_json.dumps(profile)
    profile = typed_json.restore(typed_json.loads(text), classify.Profile)
"""

import contextlib
import dataclasses
import datetime
import json
import math
import types
import typing
from typing import Any

# An object, or a list of them, longer than this is split over several lines.
WIDTH = 100


class MisfitError(ValueError):
    """Saved data that isn't what its type says."""


def dumps(value: Any) -> str:
    """Writes a value as JSON that's easy to read.

    A list of numbers stays on one line, so a deck's numbers by turn read as
    a row. Named tuples and dataclasses become objects.
    """
    return _lines(_plain(value), 0)


def loads(text: str | bytes) -> Any:
    """Reads JSON from a file or the web, which may be damaged.

    Raises:
        ValueError: It isn't JSON. That's a MisfitError for what json.loads
            doesn't refuse in that way: a number that isn't one (NaN, or too
            big to hold), and lists inside lists without end.
    """
    try:
        return json.loads(text, parse_constant=_number, parse_float=_number)
    except RecursionError as error:
        raise MisfitError("its lists are nested too deep") from error


def _number(text: str) -> float:
    """Reads a number with a decimal point, or one of JSON's odd ones."""
    number = float(text)
    if not math.isfinite(number):
        raise MisfitError(f"{text} isn't a number")
    return number


def _lines(value: Any, indent: int) -> str:
    """Writes JSON, splitting objects and lists of them if they're long."""
    line = json.dumps(value, ensure_ascii=False)
    nested = isinstance(value, dict) or (
        isinstance(value, list)
        and any(isinstance(part, (dict, list)) for part in value)
    )
    if not nested or len(line) + indent <= WIDTH:
        return line
    if isinstance(value, dict):
        start, end = "{}"
        parts = [
            f"{json.dumps(str(key), ensure_ascii=False)}: "
            f"{_lines(part, indent + 1)}"
            for key, part in value.items()
        ]
    else:
        start, end = "[]"
        parts = [_lines(part, indent + 1) for part in value]
    pad = "\n" + " " * indent
    return f"{start}{pad} " + f",{pad} ".join(parts) + f"{pad}{end}"


def _plain(value: Any) -> Any:
    """Turns a value into what JSON can hold, all the way down."""
    if isinstance(value, datetime.date):
        return value.isoformat()
    if _is_record(type(value)):
        return {
            name: _plain(getattr(value, name)) for name in _fields(type(value))
        }
    if isinstance(value, dict):
        return {key: _plain(part) for key, part in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(part) for part in value]
    return value


def restore(data: Any, shape: Any, where: str = "data") -> Any:
    """Reads a value back from its JSON.

    Args:
        data: The value as loads gives it.
        shape: Its type: a TypedDict, a named tuple, a dataclass,
            dict[int, float], tuple[float, float], int | str and so on.
        where: What the value is, for the error.

    Returns:
        The value. Anything saved that its class doesn't have is left out.

    Raises:
        MisfitError: The data doesn't fit: "ramp.yours: no 'mulls'".
    """
    kind, parts = typing.get_origin(shape), typing.get_args(shape)
    if kind in (typing.Union, types.UnionType):
        return _restore_any(data, parts, where)
    if typing.is_typeddict(shape) or _is_record(shape):
        return _restore_fields(data, shape, where)
    if kind is dict and isinstance(data, dict):
        return {
            _restore_key(key, parts[0], where): restore(
                part, parts[1], f"{where}[{key}]"
            )
            for key, part in data.items()
        }
    if kind is list and isinstance(data, list):
        return [
            restore(part, parts[0], f"{where}[{number}]")
            for number, part in enumerate(data)
        ]
    if kind is tuple and isinstance(data, list) and len(data) == len(parts):
        return tuple(
            restore(part, part_shape, f"{where}[{number}]")
            for number, (part, part_shape) in enumerate(
                zip(data, parts, strict=True)
            )
        )
    if shape in (datetime.datetime, datetime.date) and isinstance(data, str):
        return shape.fromisoformat(data)
    if not _fits(data, shape):
        raise MisfitError(f"{where}: {data!r} isn't {shape}")
    return data


def _fits(data: Any, shape: Any) -> bool:
    """Says whether text, a number or None is of a type."""
    if shape is Any:
        return True
    if typing.get_origin(shape) is typing.Literal:
        return data in typing.get_args(shape)
    if shape is float:
        # A whole number is saved, and read, as an int.
        return isinstance(data, (int, float)) and not isinstance(data, bool)
    if typing.get_origin(shape) is not None:
        # A list or a dict was wanted, and restore() found something else.
        # (Python 3.10 calls list[int] a type below, then can't test for it.)
        return False
    return isinstance(shape, type) and isinstance(data, shape)


def _restore_any(data: Any, shapes: tuple[Any, ...], where: str) -> Any:
    """Reads a value back as the first of these types it fits."""
    if data is None and types.NoneType in shapes:
        return None
    *others, last = [shape for shape in shapes if shape is not types.NoneType]
    for shape in others:
        with contextlib.suppress(MisfitError):
            return restore(data, shape, where)
    return restore(data, last, where)


def _restore_key(key: str, shape: Any, where: str) -> Any:
    """Reads a dict's key back: JSON makes text of a number."""
    if shape is not int:
        return restore(key, shape, f"{where}'s key")
    try:
        return int(key)
    except ValueError as error:
        raise MisfitError(f"{where}'s key: {key!r} isn't a number") from error


def _restore_fields(data: Any, shape: Any, where: str) -> Any:
    """Reads a TypedDict, named tuple or dataclass back."""
    if not isinstance(data, dict):
        raise MisfitError(f"{where}: {data!r} isn't {shape.__name__}")
    missing = _required(shape) - data.keys()
    if missing:
        raise MisfitError(
            f"{where}: no {', '.join(map(repr, sorted(missing)))}"
        )
    hints = typing.get_type_hints(shape)
    values = {
        name: restore(part, hints[name], f"{where}.{name}")
        for name, part in data.items()
        if name in hints
    }
    return values if typing.is_typeddict(shape) else shape(**values)


def _is_record(shape: Any) -> bool:
    """Says whether a type is a named tuple or a dataclass."""
    return isinstance(shape, type) and (
        dataclasses.is_dataclass(shape) or hasattr(shape, "_field_defaults")
    )


def _fields(shape: Any) -> list[str]:
    """Returns the names of a named tuple's or dataclass's fields."""
    if dataclasses.is_dataclass(shape):
        return [field.name for field in dataclasses.fields(shape)]
    return list(shape._fields)


def _required(shape: Any) -> set[str]:
    """Returns the names a value of a type can't do without."""
    if typing.is_typeddict(shape):
        return set(shape.__required_keys__)
    if dataclasses.is_dataclass(shape):
        return {
            field.name
            for field in dataclasses.fields(shape)
            if field.default is dataclasses.MISSING
            and field.default_factory is dataclasses.MISSING
        }
    return set(shape._fields) - set(shape._field_defaults)
