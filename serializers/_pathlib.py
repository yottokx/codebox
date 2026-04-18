"""pathlib の型シリアライザ。

対応型 (PurePath のすべてのサブクラス):
  - pathlib.Path / PosixPath / WindowsPath
  - pathlib.PurePosixPath / PureWindowsPath

"type" フィールドは常に "PurePath"、"class" フィールドに実クラス名を保存する。
デシリアライズ時は実クラスを優先し、OS 非互換な場合は pathlib.Path にフォールバックする。
"""
from __future__ import annotations

import pathlib

from . import register


@register(pathlib.PurePath)
class PurePathSerializer:
    @staticmethod
    def serialize(value: pathlib.PurePath) -> dict:
        return {
            "type": "PurePath",
            "class": type(value).__name__,
            "value": value.as_posix(),
        }

    @staticmethod
    def deserialize(data: dict) -> pathlib.PurePath:
        cls_name = data.get("class", "Path")
        cls = getattr(pathlib, cls_name, pathlib.Path)
        try:
            return cls(data["value"])
        except NotImplementedError:
            # 異なる OS 向けのパス型 (例: Linux で WindowsPath) はフォールバック
            return pathlib.Path(data["value"])
