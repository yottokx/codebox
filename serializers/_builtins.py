"""組み込み型のシリアライザ。"""
from __future__ import annotations

import base64
import math

from . import register

# ──────────────────────────────────────────────
# スカラー型
# ──────────────────────────────────────────────

@register(bool)
class BoolSerializer:
    @staticmethod
    def serialize(value: bool) -> dict:
        return {"type": "bool", "value": value}

    @staticmethod
    def deserialize(data: dict) -> bool:
        return bool(data["value"])


@register(int)
class IntSerializer:
    @staticmethod
    def serialize(value: int) -> dict:
        return {"type": "int", "value": value}

    @staticmethod
    def deserialize(data: dict) -> int:
        return int(data["value"])


_FLOAT_SPECIAL_INV = {"nan": math.nan, "inf": math.inf, "-inf": -math.inf}


@register(float)
class FloatSerializer:
    @staticmethod
    def serialize(value: float) -> dict:
        if math.isnan(value):
            return {"type": "float", "value": "nan"}
        if math.isinf(value):
            return {"type": "float", "value": "inf" if value > 0 else "-inf"}
        return {"type": "float", "value": value}

    @staticmethod
    def deserialize(data: dict) -> float:
        v = data["value"]
        return _FLOAT_SPECIAL_INV[v] if isinstance(v, str) else float(v)


@register(complex)
class ComplexSerializer:
    @staticmethod
    def serialize(value: complex) -> dict:
        return {"type": "complex", "value": {"real": value.real, "imag": value.imag}}

    @staticmethod
    def deserialize(data: dict) -> complex:
        v = data["value"]
        return complex(v["real"], v["imag"])


@register(str)
class StrSerializer:
    @staticmethod
    def serialize(value: str) -> dict:
        return {"type": "str", "value": value}

    @staticmethod
    def deserialize(data: dict) -> str:
        return str(data["value"])


@register(bytes)
class BytesSerializer:
    @staticmethod
    def serialize(value: bytes) -> dict:
        return {"type": "bytes", "value": base64.b64encode(value).decode("ascii")}

    @staticmethod
    def deserialize(data: dict) -> bytes:
        return base64.b64decode(data["value"])


@register("NoneType")
class NoneTypeSerializer:
    @staticmethod
    def serialize(value: None) -> dict:
        return {"type": "NoneType", "value": None}

    @staticmethod
    def deserialize(data: dict) -> None:
        return None


# ──────────────────────────────────────────────
# コレクション型
# ──────────────────────────────────────────────

@register(list)
class ListSerializer:
    @staticmethod
    def serialize(value: list) -> dict:
        from . import serialize as _s
        return {"type": "list", "value": [_s(item) for item in value]}

    @staticmethod
    def deserialize(data: dict) -> list:
        from . import deserialize as _d
        return [_d(item) for item in data["value"]]


@register(tuple)
class TupleSerializer:
    @staticmethod
    def serialize(value: tuple) -> dict:
        from . import serialize as _s
        return {"type": "tuple", "value": [_s(item) for item in value]}

    @staticmethod
    def deserialize(data: dict) -> tuple:
        from . import deserialize as _d
        return tuple(_d(item) for item in data["value"])


@register(dict)
class DictSerializer:
    @staticmethod
    def serialize(value: dict) -> dict:
        # キーの型情報を保持するため [[key, value], ...] 形式で保存する
        from . import serialize as _s
        return {"type": "dict", "value": [[_s(k), _s(v)] for k, v in value.items()]}

    @staticmethod
    def deserialize(data: dict) -> dict:
        from . import deserialize as _d
        return {_d(k): _d(v) for k, v in data["value"]}


@register(set)
class SetSerializer:
    @staticmethod
    def serialize(value: set) -> dict:
        from . import serialize as _s
        return {"type": "set", "value": [_s(item) for item in value]}

    @staticmethod
    def deserialize(data: dict) -> set:
        from . import deserialize as _d
        return {_d(item) for item in data["value"]}


@register(frozenset)
class FrozensetSerializer:
    @staticmethod
    def serialize(value: frozenset) -> dict:
        from . import serialize as _s
        return {"type": "frozenset", "value": [_s(item) for item in value]}

    @staticmethod
    def deserialize(data: dict) -> frozenset:
        from . import deserialize as _d
        return frozenset(_d(item) for item in data["value"])
