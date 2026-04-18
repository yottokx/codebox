"""
値のシリアライズ / デシリアライズ。

serialize(value)           → {"type": str, ...}  ※ JSON シリアライズ可能
deserialize(data)          → 元の値
deserialize_as(data, hint) → 型ヒント付きで元の値を復元

シリアライザの登録は @register デコレータで行う:

    @register(MyType)           # MyType.__name__ をキーに登録
    @register(MyType, "alias")  # 複数キーで登録
    class MySerializer:
        @staticmethod
        def serialize(value) -> dict: ...
        @staticmethod
        def deserialize(data: dict): ...

serialize() はクラスの MRO を辿って最初に一致する登録済み型を使用する。
deserialize() は data["type"] を直接キーとして参照する。
deserialize_as() はジェネリック型ヒント (list[int], dict[str, int] 等) を
受け取り、各要素を指定の型に強制変換しながら復元する。
"""
from __future__ import annotations

import typing
from typing import Any, get_args, get_origin

# Union の origin 集合: typing.Union (全バージョン) + types.UnionType (Python 3.10+)
_UNION_ORIGINS: set = {typing.Union}
try:
    import types as _types_mod
    _UNION_ORIGINS.add(_types_mod.UnionType)
except AttributeError:
    pass

_REGISTRY: dict[str, Any] = {}


def register(*types: type | str):
    """シリアライザクラスを 1 つ以上の型/名前に紐付けるデコレータ。"""
    def decorator(cls):
        for tp in types:
            key = tp.__name__ if isinstance(tp, type) else tp
            _REGISTRY[key] = cls
        return cls
    return decorator


def _lookup(value: Any):
    """MRO を辿って最初に見つかった登録済みシリアライザを返す。

    非組み込み型は "module.name" の修飾キーを先に探す。
    これにより numpy.bool_ (numpy 2.x では __name__ == "bool") などの
    組み込み型との名前衝突を回避する。
    """
    for cls in type(value).__mro__:
        if cls.__module__ not in ("builtins", "__builtin__"):
            serializer = _REGISTRY.get(f"{cls.__module__}.{cls.__name__}")
            if serializer is not None:
                return serializer
        serializer = _REGISTRY.get(cls.__name__)
        if serializer is not None:
            return serializer
    raise TypeError(f"シリアライズ未対応の型: {type(value).__name__!r}")


def serialize(value: Any) -> dict:
    """値を型情報付き dict に変換する。"""
    return _lookup(value).serialize(value)


def deserialize(data: dict) -> Any:
    """型情報付き dict から元の値を復元する。"""
    name = data["type"]
    serializer = _REGISTRY.get(name)
    if serializer is None:
        raise TypeError(f"デシリアライズ未対応の型: {name!r}")
    return serializer.deserialize(data)


# ---------------------------------------------------------------------------
# ジェネリック型ヒント付きデシリアライズ
# ---------------------------------------------------------------------------

def deserialize_as(data: dict, hint: Any) -> Any:
    """型ヒントを使ってデシリアライズする。

    ジェネリック型ヒント (list[int], dict[str, float], tuple[int, str],
    set[bytes], frozenset[str], typing.List[int] など) を受け取り、
    各要素を再帰的に指定型へ変換しながら復元する。
    Optional[T] / Union[T1, T2, ...] / T | U にも対応する。
    ジェネリックでない型ヒント (int, str, ...) の場合は通常の
    deserialize() にフォールバックする。

    Examples
    --------
    >>> data = serialize([1, 2, 3])
    >>> deserialize_as(data, list[int])
    [1, 2, 3]

    >>> data = serialize({"a": 1, "b": 2})
    >>> deserialize_as(data, dict[str, int])
    {'a': 1, 'b': 2}

    >>> data = serialize((True, 3.14, "hi"))
    >>> deserialize_as(data, tuple[bool, float, str])
    (True, 3.14, 'hi')

    >>> from typing import Optional
    >>> data = serialize(None)
    >>> deserialize_as(data, Optional[int])   # None を返す
    None

    >>> data = serialize(42)
    >>> deserialize_as(data, Optional[int])   # int として復元
    42

    >>> from typing import Union
    >>> data = serialize([1, 2, 3])
    >>> deserialize_as(data, Union[list[int], str])
    [1, 2, 3]
    """
    origin = get_origin(hint)
    args = get_args(hint)

    # ジェネリックでない型ヒント → 通常のデシリアライズ
    if origin is None:
        return deserialize(data)

    # Optional[T] / Union[T1, T2, ...] / T | U
    if origin in _UNION_ORIGINS:
        union_args = get_args(hint)
        # データが None 型なら即座に None を返す
        if data.get("type") == "NoneType":
            return None
        # Union 内にジェネリック型があればデータの collection 型と照合する
        _COLL_ORIGIN_MAP = {
            list: "list", tuple: "tuple", dict: "dict",
            set: "set", frozenset: "frozenset",
        }
        data_tp = data.get("type", "")
        for arg in union_args:
            if arg is type(None):
                continue
            arg_orig = get_origin(arg)
            if arg_orig is not None and _COLL_ORIGIN_MAP.get(arg_orig) == data_tp:
                return deserialize_as(data, arg)
        # 非ジェネリック型またはマッチなし → データ主導で復元
        return deserialize(data)

    # list[T]
    if origin is list:
        item_hint = args[0] if args else None
        items = data["value"]
        if item_hint is None:
            return [deserialize(item) for item in items]
        return [deserialize_as(item, item_hint) for item in items]

    # tuple[T1, T2, ...] または tuple[T, ...]
    if origin is tuple:
        items = data["value"]
        if not args:
            return tuple(deserialize(item) for item in items)
        # tuple[T, ...] (可変長)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(deserialize_as(item, args[0]) for item in items)
        # tuple[T1, T2, ...] (固定長)
        return tuple(
            deserialize_as(item, h)
            for item, h in zip(items, args)
        )

    # dict[K, V]
    if origin is dict:
        key_hint = args[0] if args else None
        val_hint = args[1] if len(args) > 1 else None
        result = {}
        for k_data, v_data in data["value"]:
            k = deserialize_as(k_data, key_hint) if key_hint else deserialize(k_data)
            v = deserialize_as(v_data, val_hint) if val_hint else deserialize(v_data)
            result[k] = v
        return result

    # set[T]
    if origin is set:
        item_hint = args[0] if args else None
        if item_hint is None:
            return {deserialize(item) for item in data["value"]}
        return {deserialize_as(item, item_hint) for item in data["value"]}

    # frozenset[T]
    if origin is frozenset:
        item_hint = args[0] if args else None
        if item_hint is None:
            return frozenset(deserialize(item) for item in data["value"])
        return frozenset(deserialize_as(item, item_hint) for item in data["value"])

    # その他のジェネリック型 → 通常のデシリアライズにフォールバック
    return deserialize(data)


# 各モジュールをインポートして登録を実行する
from . import _builtins                  # noqa: E402, F401
from . import _datetime                  # noqa: E402, F401
from . import _pathlib                   # noqa: E402, F401
from . import _enum                      # noqa: E402, F401

try:
    from . import _numpy                 # noqa: E402, F401
except ImportError:
    pass

try:
    from . import _pandas                # noqa: E402, F401
except ImportError:
    pass

try:
    from . import _pillow                # noqa: E402, F401
except ImportError:
    pass
