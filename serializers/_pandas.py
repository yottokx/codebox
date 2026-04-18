"""pandas 型のシリアライザ。

対応型:
  - pandas.DataFrame  → JSON (orient="split") + dtype 情報
  - pandas.Series     → JSON (orient="split") + dtype / name 情報
  - pandas.Index      → data list + dtype / name 情報
                        (RangeIndex / MultiIndex などサブクラスも MRO で処理)

DataFrame / Series の JSON シリアライズには pandas の to_json() を使用し
datetime 列・NaN・Infinity などの特殊値を正しく処理する。
"""
from __future__ import annotations

import io

import pandas as pd

from . import register


@register(pd.DataFrame)
class DataFrameSerializer:
    @staticmethod
    def serialize(value: pd.DataFrame) -> dict:
        buf = io.StringIO()
        value.to_json(buf, orient="split", date_format="iso",
                      force_ascii=False, default_handler=str)
        return {
            "type": "DataFrame",
            "json": buf.getvalue(),
            "dtypes": {str(col): str(dt) for col, dt in value.dtypes.items()},
        }

    @staticmethod
    def deserialize(data: dict) -> pd.DataFrame:
        df = pd.read_json(io.StringIO(data["json"]), orient="split")
        for col, dtype in data.get("dtypes", {}).items():
            try:
                df[col] = df[col].astype(dtype)
            except (ValueError, TypeError, KeyError):
                pass
        return df


def _to_json_safe(v):
    """numpy スカラーなど json.dumps 非対応の値を Python ネイティブ型に変換する。"""
    if hasattr(v, "item"):          # numpy スカラー → Python ネイティブ型
        return v.item()
    return v


@register(pd.Series)
class SeriesSerializer:
    @staticmethod
    def serialize(value: pd.Series) -> dict:
        buf = io.StringIO()
        value.to_json(buf, orient="split", date_format="iso",
                      force_ascii=False, default_handler=str)
        return {
            "type": "Series",
            "json": buf.getvalue(),
            "name": _to_json_safe(value.name),
            "dtype": str(value.dtype),
        }

    @staticmethod
    def deserialize(data: dict) -> pd.Series:
        s = pd.read_json(io.StringIO(data["json"]), orient="split", typ="series")
        s.name = data.get("name")
        try:
            s = s.astype(data["dtype"])
        except (ValueError, TypeError):
            pass
        return s


@register(pd.Index)
class IndexSerializer:
    @staticmethod
    def serialize(value: pd.Index) -> dict:
        return {
            "type": "Index",
            "data": value.tolist(),
            "dtype": str(value.dtype),
            "name": _to_json_safe(value.name),
        }

    @staticmethod
    def deserialize(data: dict) -> pd.Index:
        return pd.Index(data["data"], dtype=data["dtype"], name=data.get("name"))
