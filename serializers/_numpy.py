"""NumPy 型のシリアライザ。

対応型:
  - numpy.ndarray   → dtype / shape / データ
  - numpy スカラー  → numpy.generic のすべてのサブクラス
                     (int8/16/32/64, uint8/16/32/64,
                      float16/32/64, complex64/128, bool_ など)

ndarray のシリアライズ形式 (データサイズ < 4KB):
    {
        "type":     "ndarray",
        "dtype":    "float64",
        "shape":    [3, 4],
        "encoding": "list",
        "data":     [[...], ...],   # ndarray.tolist() の結果
    }

ndarray のシリアライズ形式 (データサイズ >= 4KB):
    {
        "type":     "ndarray",
        "dtype":    "float64",
        "shape":    [3, 4],
        "encoding": "base64",
        "data":     "<base64>",     # C-contiguous バイト列を Base64 エンコード
    }

numpy スカラーのシリアライズ形式:
    {
        "type":  "generic",
        "dtype": "int64",
        "value": 42,                # Python ネイティブ値 (.item())
    }
"""
from __future__ import annotations

import base64

import numpy as np

from . import register, _REGISTRY

_BASE64_THRESHOLD = 4 * 1024  # 4 KB


@register(np.ndarray)
class NdarraySerializer:
    @staticmethod
    def serialize(value: np.ndarray) -> dict:
        if value.nbytes >= _BASE64_THRESHOLD:
            encoded = base64.b64encode(
                np.ascontiguousarray(value).tobytes()
            ).decode("ascii")
            return {
                "type":     "ndarray",
                "dtype":    str(value.dtype),
                "shape":    list(value.shape),
                "encoding": "base64",
                "data":     encoded,
            }
        return {
            "type":     "ndarray",
            "dtype":    str(value.dtype),
            "shape":    list(value.shape),
            "encoding": "list",
            "data":     value.tolist(),
        }

    @staticmethod
    def deserialize(data: dict) -> np.ndarray:
        encoding = data.get("encoding", "list")
        if encoding == "base64":
            raw = base64.b64decode(data["data"])
            arr = np.frombuffer(raw, dtype=np.dtype(data["dtype"]))
        else:
            arr = np.array(data["data"], dtype=np.dtype(data["dtype"]))
        return arr.reshape(data["shape"])


@register(np.generic)
class NumpyScalarSerializer:
    @staticmethod
    def serialize(value: np.generic) -> dict:
        return {
            "type":  "generic",
            "dtype": str(value.dtype),
            "value": value.item(),
        }

    @staticmethod
    def deserialize(data: dict) -> np.generic:
        return np.dtype(data["dtype"]).type(data["value"])


# numpy 2.x では numpy.bool_.__name__ == "bool" となり builtins.bool と衝突するため
# モジュール修飾キー "numpy.bool" (または "numpy.bool_") で明示的に登録する
_REGISTRY[f"{np.bool_.__module__}.{np.bool_.__name__}"] = NumpyScalarSerializer
