"""
スニペット実行ランナー (サブプロセスで実行される内部スクリプト)。

sys.argv: [this_script, code_file, func_name, args_file,
           extra_paths_json?, composition_snippets_file?]
  args_file                 : serializers でシリアライズされた引数リスト (JSON) を含む一時ファイルパス
  extra_paths_json          : sys.path に追加するディレクトリの JSON 配列文字列 (省略可)
  composition_snippets_file : コンポジション用スニペット一覧 JSON ファイルパス (省略可)
stdout  : JSON {"stdout": str, "return_value": any,
                "return_value_typed": dict|null, "error": str|null}
"""
import io
import json
import re
import sys
import traceback
from pathlib import Path

# serializers をインポートできるようパッケージルートを追加
_pkg_root = str(Path(__file__).parent)
if _pkg_root not in sys.path:
    sys.path.insert(0, _pkg_root)

_, code_file, func_name, args_file = sys.argv[:4]

# 引数ファイルを読み込む
with open(args_file, encoding='utf-8') as _af:
    _serialized_args = json.load(_af)

# 追加 sys.path (argv[4])
if len(sys.argv) > 4:
    for _p in json.loads(sys.argv[4]):
        if _p not in sys.path:
            sys.path.insert(0, _p)

# コンポジション用スニペットファイル (argv[5])
_composition_snippets = None
if len(sys.argv) > 5:
    with open(sys.argv[5], encoding='utf-8') as _sf:
        _composition_snippets = json.load(_sf)

try:
    import serializers as _ser_args
    args = []
    for _sa in _serialized_args:
        if isinstance(_sa, dict) and ("__default_expr__" in _sa or "__expr__" in _sa):
            # exec() 後に _ns で解決するセンチネル: そのまま保持
            args.append(_sa)
        elif isinstance(_sa, dict) and "type" in _sa:
            try:
                args.append(_ser_args.deserialize(_sa))
            except Exception:
                args.append(_sa)
        else:
            args.append(_sa)
except Exception:
    args = _serialized_args

with open(code_file, encoding='utf-8') as _f:
    _code = _f.read()

_real_stdout = sys.stdout
_cap = io.StringIO()
sys.stdout = _cap

_return_value = None
_error = None


def _sanitize_title(title: str) -> str:
    """タイトル → 有効な Python 識別子 (executor.sanitize_title と同ロジック)。"""
    name = re.sub(r'[^a-zA-Z0-9_]', '_', title.strip())
    if not name:
        return '_snippet'
    if name[0].isdigit():
        name = '_' + name
    return name


def _make_snippet_func(scode: str, sfunc_name: str):
    """スニペットコードを実行してエントリー関数を呼ぶクロージャを返す。"""
    def _snippet_func(*args, **kwargs):
        _sns = {}
        exec(compile(scode, f'<snippet:{sfunc_name}>', 'exec'), _sns)  # noqa: S102
        _fn = _sns.get(sfunc_name)
        if _fn is None:
            raise NameError(
                f"スニペット '{sfunc_name}' のエントリーポイントが見つかりません"
            )
        return _fn(*args, **kwargs)
    _snippet_func.__name__ = sfunc_name
    return _snippet_func


try:
    _ns = {}

    # コンポジションモード: 全スニペットを名前空間に追加してからコードを実行する
    if _composition_snippets is not None:
        for _sdata in _composition_snippets:
            _sfunc_name = _sanitize_title(_sdata["title"])
            _ns[_sfunc_name] = _make_snippet_func(_sdata["code"], _sfunc_name)

    exec(compile(_code, code_file, 'exec'), _ns)  # noqa: S102
    if func_name:
        _fn = _ns.get(func_name)
        if _fn is None:
            raise NameError(f"エントリーポイント '{func_name}' がコード内に見つかりません")
        # __default_expr__ センチネルをスニペットの名前空間で評価して解決する
        _resolved = [
            eval(_a.get("__default_expr__") or _a.get("__expr__"), _ns)  # noqa: S307
            if isinstance(_a, dict) and ("__default_expr__" in _a or "__expr__" in _a)
            else _a
            for _a in args
        ]
        # *args / **kwargs センチネルを展開して関数を呼び出す
        _positional: list = []
        _keyword:    dict = {}
        for _a in _resolved:
            if isinstance(_a, dict) and "__varargs__" in _a:
                _positional.extend(_a["__varargs__"])
            elif isinstance(_a, dict) and "__varkwargs__" in _a:
                _keyword.update(_a["__varkwargs__"])
            else:
                _positional.append(_a)
        _return_value = _fn(*_positional, **_keyword)
except Exception:
    _error = traceback.format_exc()
finally:
    sys.stdout = _real_stdout

# 型付きシリアライズ (None を含む全ての戻り値を対象とする)
_return_value_typed = None
if not _error:
    try:
        import serializers as _ser
        _return_value_typed = _ser.serialize(_return_value)
    except Exception:
        _return_value_typed = {
            "type": "__unserializable__",
            "typename": type(_return_value).__qualname__,
        }

_result = {
    "stdout":              _cap.getvalue(),
    "return_value":        _return_value,
    "return_value_typed":  _return_value_typed,
    "error":               _error,
}

# return_value が JSON シリアライズできない場合は repr に変換
try:
    json.dumps(_result["return_value"])
except (TypeError, ValueError):
    _result["return_value"] = repr(_result["return_value"])

print(json.dumps(_result, ensure_ascii=False))
