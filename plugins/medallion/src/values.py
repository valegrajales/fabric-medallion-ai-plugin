"""Shared by the local checker and the generated Spark gate; standard library only."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re


def typed_value(value, kind):
    if value is None:
        return None
    if kind == "string" and type(value) is str:
        return value
    if kind == "boolean" and type(value) in (int, bool) and value in (0, 1):
        return bool(value)
    if kind in ("int", "bigint") and type(value) is int:
        limit = 2 ** (31 if kind == "int" else 63)
        if -limit <= value < limit:
            return value
    if kind == "date":
        if type(value) is date:
            return value
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            return date.fromisoformat(value)
    if kind == "timestamp":
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d{1,6})?", value):
            value = datetime.fromisoformat(value)
        if isinstance(value, datetime) and value.tzinfo is None:
            return value
    if kind.startswith("decimal(") and isinstance(value, (str, Decimal)):
        precision, scale = map(int, kind[8:-1].split(","))
        try:
            number = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError("Invalid exact decimal") from exc
        if (number.is_finite() and number.as_tuple().exponent == -scale
                and len(number.as_tuple().digits) <= precision):
            return number
    raise ValueError("Expected a value with type and precision " + kind)


def typed_row(row, types):
    return tuple(typed_value(row[k], kind) for k, kind in types.items())
