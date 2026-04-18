"""enum.Enum サブクラスのシリアライザ。

MRO ルックアップにより enum.Enum のすべてのサブクラスを処理する。
デシリアライズ時はモジュールパスとクラス名からクラスを動的にインポートする。

シリアライズ形式:
    {
        "type": "Enum",
        "class": "mymodule.MyEnum",   # モジュール付き完全修飾名
        "name": "MEMBER_NAME",        # メンバ名
    }
"""
from __future__ import annotations

import enum
import importlib

from . import register


@register(enum.Enum)
class EnumSerializer:
    @staticmethod
    def serialize(value: enum.Enum) -> dict:
        cls = type(value)
        return {
            "type": "Enum",
            "class": f"{cls.__module__}.{cls.__qualname__}",
            "name": value.name,
        }

    @staticmethod
    def deserialize(data: dict) -> enum.Enum:
        class_path = data["class"]
        module_path, _, class_name = class_path.rpartition(".")
        module = importlib.import_module(module_path)
        cls = getattr(module, class_name)
        return cls[data["name"]]
