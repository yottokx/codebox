"""
スニペット実行モジュール。

  sanitize_title(title)          → 有効な Python 識別子
  get_func_params(code, name)    → [(名, デフォルトソース or None, 型ヒント or None), ...] / None
  resolve_python(active_env)     → (python_exe, label)
  SnippetRunner                  → QProcess ベースの非同期ランナー
"""
import ast
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

_RUNNER_SCRIPT = str(Path(__file__).parent / "_runner.py")


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------
def sanitize_title(title: str) -> str:
    """タイトル文字列を有効な Python 識別子に変換する。
    例: "fetch json" → "fetch_json", "2fast" → "_2fast"
    """
    name = re.sub(r'[^a-zA-Z0-9_]', '_', title.strip())
    if not name:
        return "_snippet"
    if name[0].isdigit():
        name = '_' + name
    return name


def get_func_params(code: str, func_name: str) -> list[tuple[str, str | None, str | None]] | None:
    """code 内の func_name 関数の引数情報を返す。
    戻り値: [(引数名, デフォルト値の文字列表現 or None, 型ヒントの文字列 or None), ...]
    *args は ("*args", None, hint)、**kwargs は ("**kwargs", None, hint) で返す。
    関数が見つからない場合は None を返す。
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            args = [
                arg for arg in node.args.args
                if arg.arg not in ('self', 'cls')
            ]
            defaults = node.args.defaults  # 右詰め (末尾 N 個に対応)
            n_no_default = len(args) - len(defaults)
            result = []
            for i, arg in enumerate(args):
                hint = ast.unparse(arg.annotation) if arg.annotation is not None else None
                if i < n_no_default:
                    result.append((arg.arg, None, hint))
                else:
                    result.append((arg.arg, ast.unparse(defaults[i - n_no_default]), hint))
            # *args (可変長位置引数)
            if node.args.vararg is not None:
                va = node.args.vararg
                hint = ast.unparse(va.annotation) if va.annotation is not None else None
                result.append(("*" + va.arg, None, hint))
            # **kwargs (可変長キーワード引数)
            if node.args.kwarg is not None:
                kw = node.args.kwarg
                hint = ast.unparse(kw.annotation) if kw.annotation is not None else None
                result.append(("**" + kw.arg, None, hint))
            return result
    return None


def build_import_map(code: str) -> dict[str, str]:
    """コード内の import 文を解析してエイリアス → 完全修飾名のマップを返す。

    例:
        from PIL import Image       → {"Image": "PIL.Image"}
        import pandas as pd         → {"pd": "pandas"}
        from datetime import datetime → {"datetime": "datetime.datetime"}
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return {}
    mapping: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name
                mapping[local] = alias.name
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for alias in node.names:
                local = alias.asname or alias.name
                full  = f"{module}.{alias.name}" if module else alias.name
                mapping[local] = full
    return mapping


def get_return_hint(code: str, func_name: str) -> str | None:
    """code 内の func_name 関数の戻り値型アノテーションを文字列で返す。"""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            if node.returns is not None:
                return ast.unparse(node.returns)
    return None


def parse_codebox_hint(annotation: str) -> dict | None:
    """Annotated[X, {'codebox': {...}}] から codebox dict を返す。

    Annotated でない、または codebox キーがない場合は None を返す。
    arg_dialog._extract_codebox_hint と同じロジックを UI 非依存で提供する。
    """
    s = annotation.strip()
    if not (s.startswith("Annotated[") and s.endswith("]")):
        return None
    inner = s[10:-1]
    depth = 0
    for i, ch in enumerate(inner):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            try:
                meta = ast.literal_eval(inner[i + 1:].strip())
                if isinstance(meta, dict):
                    return meta.get("codebox")
            except Exception:
                pass
            return None
    return None


def build_alias_map(code: str) -> dict[str, str]:
    """コード内のトップレベル型エイリアス定義を返す。

    例:
        Slider100 = Annotated[float, ...]  → {"Slider100": "Annotated[float, ...]"}
        MyImage   = PIL.Image.Image        → {"MyImage": "PIL.Image.Image"}
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return {}
    mapping: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    mapping[target.id] = ast.unparse(node.value)
        elif isinstance(node, ast.AnnAssign):
            # x: TypeAlias = ... 形式 (PEP 613)
            if isinstance(node.target, ast.Name) and node.value is not None:
                mapping[node.target.id] = ast.unparse(node.value)
    return mapping


def resolve_alias(hint: str, alias_map: dict[str, str]) -> str:
    """型ヒント文字列をユーザー定義エイリアスで展開する。

    単純な識別子 (括弧・ドットを含まない名前) のみ対象とする。
    例:
        "Slider100" + {"Slider100": "Annotated[float, ...]"} → "Annotated[float, ...]"
        "pd.DataFrame" → そのまま (ドットを含む → 対象外)
    """
    if not hint or not alias_map:
        return hint
    stripped = hint.strip()
    if stripped.isidentifier() and stripped in alias_map:
        return alias_map[stripped]
    return hint


def resolve_hint(hint: str, import_map: dict[str, str]) -> str:
    """型ヒント文字列を import マップで完全修飾名に解決する。

    例:
        "Image.Image" + {"Image": "PIL.Image"} → "PIL.Image.Image"
        "pd.DataFrame" + {"pd": "pandas"}       → "pandas.DataFrame"
    """
    if not hint or not import_map:
        return hint
    head, _, tail = hint.partition(".")
    if head in import_map:
        resolved = import_map[head]
        return f"{resolved}.{tail}" if tail else resolved
    return hint


def resolve_python(active_env: dict | None) -> tuple[str, str]:
    """(python_exe_path, label) を返す。
    active_env が None または venv の python.exe が存在しない場合は
    現在のプロセスの Python を使用する。
    """
    if active_env:
        venv = Path(active_env["path"])
        for cand in (venv / "Scripts" / "python.exe", venv / "bin" / "python"):
            if cand.exists():
                return str(cand), active_env["name"]
    return sys.executable, Path(sys.executable).name


# ---------------------------------------------------------------------------
# SnippetRunner
# ---------------------------------------------------------------------------
class SnippetRunner(QObject):
    """スニペットをサブプロセスで非同期実行する。

    Signals:
        started()               — 実行開始時
        stderr_line(str)        — サブプロセスの stderr 行
        finished(dict)          — 実行完了時
            dict keys: stdout, return_value, error (str|None), exit_code
    """
    started     = Signal()
    stderr_line = Signal(str)
    finished    = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process:          QProcess | None = None
        self._buf               = ""
        self._tmpfile:          str | None = None
        self._tmpargsfile:      str | None = None
        self._tmpsnippetsfile:  str | None = None
        self._killed            = False

    @property
    def is_running(self) -> bool:
        return self._process is not None

    def stop(self) -> None:
        """実行中のプロセスを強制終了する。"""
        if self._process is not None:
            self._killed = True
            self._process.kill()

    def run(
        self,
        python_exe: str,
        code: str,
        func_name: str,
        args: list,
        extra_paths: list[str] | None = None,
        snippets: list[dict] | None = None,
    ) -> None:
        """スニペット/コンポジションを実行する。既に実行中の場合は何もしない。

        snippets: コンポジション実行時に名前空間へ注入するスニペット一覧
                  [{"title": str, "code": str}, ...]。None のとき通常スニペット実行。
        """
        if self._process is not None:
            return

        # コードを一時ファイルに書き出す
        tmp = tempfile.NamedTemporaryFile(
            mode='w', suffix='.py', encoding='utf-8', delete=False
        )
        tmp.write(code)
        tmp.close()
        self._tmpfile = tmp.name
        self._buf = ""

        # 引数を serializers でシリアライズして一時ファイルに書き出す。
        # json.dumps(args, default=repr) では PIL Image / DataFrame 等が
        # repr 文字列に化けてしまうため、型情報付きシリアライズを使う。
        # コマンドライン長制限 (Windows: ~32KB) も回避できる。
        try:
            import serializers as _ser
            _serialized = []
            for _a in args:
                if isinstance(_a, dict) and "__default_expr__" in _a:
                    # ランナー側で eval するセンチネル: そのまま通す
                    _serialized.append(_a)
                else:
                    try:
                        _serialized.append(_ser.serialize(_a))
                    except Exception:
                        _serialized.append({"type": "str", "value": repr(_a)})
        except ImportError:
            _serialized = [{"type": "str", "value": repr(_a)} for _a in args]

        tmp_args = tempfile.NamedTemporaryFile(
            mode='w', suffix='_args.json', encoding='utf-8', delete=False
        )
        json.dump(_serialized, tmp_args, ensure_ascii=False)
        tmp_args.close()
        self._tmpargsfile = tmp_args.name

        # コンポジション用スニペット一覧を一時ファイルに書き出す
        if snippets is not None:
            tmp_snip = tempfile.NamedTemporaryFile(
                mode='w', suffix='_snippets.json', encoding='utf-8', delete=False
            )
            json.dump(
                [{"title": s["title"], "code": s["code"]} for s in snippets],
                tmp_snip,
                ensure_ascii=False,
            )
            tmp_snip.close()
            self._tmpsnippetsfile = tmp_snip.name
        else:
            self._tmpsnippetsfile = None

        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUNBUFFERED", "1")

        try:
            import db as _db
            import base64 as _b64
            if _db.get_setting("proxy_enabled") == "1" and _db.get_setting("proxy_set_env") == "1":
                host = _db.get_setting("proxy_host") or ""
                port = _db.get_setting("proxy_port") or "8080"
                user = _db.get_setting("proxy_user") or ""
                password = ""
                enc_b64 = _db.get_setting("proxy_password_enc")
                if enc_b64:
                    try:
                        import crypto as _crypto
                        import session as _session
                        master_pw = _session.get_session_master_pw()
                        salt_b64 = _db.get_setting("master_pw_kdf_salt")
                        if master_pw and salt_b64:
                            salt = _b64.b64decode(salt_b64)
                            password = _crypto.decrypt(_b64.b64decode(enc_b64), master_pw, salt)
                    except Exception:
                        pass
                if user and password:
                    proxy_url = f"http://{user}:{password}@{host}:{port}"
                elif user:
                    proxy_url = f"http://{user}@{host}:{port}"
                else:
                    proxy_url = f"http://{host}:{port}"
                env.insert("HTTP_PROXY",  proxy_url)
                env.insert("HTTPS_PROXY", proxy_url)
                env.insert("http_proxy",  proxy_url)
                env.insert("https_proxy", proxy_url)
        except Exception:
            pass

        # argv[4]: extra_paths (JSON 文字列) — snippets がある場合は必須
        # argv[5]: composition_snippets_file パス (省略可)
        argv = [
            _RUNNER_SCRIPT,
            self._tmpfile,
            func_name,
            self._tmpargsfile,
        ]
        if extra_paths or snippets is not None:
            argv.append(json.dumps(extra_paths or [], ensure_ascii=False))
        if snippets is not None:
            argv.append(self._tmpsnippetsfile)

        self._process = QProcess(self)
        self._process.setProcessEnvironment(env)
        self._process.setProgram(python_exe)
        self._process.setArguments(argv)
        self._process.readyReadStandardOutput.connect(self._on_stdout)
        self._process.readyReadStandardError.connect(self._on_stderr)
        self._process.finished.connect(self._on_finished)

        self.started.emit()
        self._process.start()

    # ------------------------------------------------------------------
    def _on_stdout(self) -> None:
        if self._process:
            self._buf += bytes(
                self._process.readAllStandardOutput()
            ).decode('utf-8', errors='replace')

    def _on_stderr(self) -> None:
        if self._process:
            text = bytes(
                self._process.readAllStandardError()
            ).decode('utf-8', errors='replace').strip()
            if text:
                self.stderr_line.emit(text)

    def _on_finished(self, exit_code: int, _) -> None:
        proc = self._process
        self._process = None
        killed = self._killed
        self._killed = False

        # finished シグナルの前に readyReadStandardOutput が全部届くとは限らない
        # (Qt 公式仕様)。パイプに残ったデータを明示的にドレインする。
        if proc is not None:
            remaining = bytes(proc.readAllStandardOutput()).decode('utf-8', errors='replace')
            if remaining:
                self._buf += remaining

        if self._tmpfile:
            try:
                os.unlink(self._tmpfile)
            except OSError:
                pass
            self._tmpfile = None

        if self._tmpargsfile:
            try:
                os.unlink(self._tmpargsfile)
            except OSError:
                pass
            self._tmpargsfile = None

        if self._tmpsnippetsfile:
            try:
                os.unlink(self._tmpsnippetsfile)
            except OSError:
                pass
            self._tmpsnippetsfile = None

        if killed:
            result = {
                "stdout": self._buf,
                "return_value": None,
                "error": None,
                "killed": True,
            }
        else:
            try:
                result = json.loads(self._buf.strip())
            except (json.JSONDecodeError, ValueError):
                result = {
                    "stdout": self._buf,
                    "return_value": None,
                    "error": f"ランナー出力のパースに失敗しました (exit_code={exit_code})",
                }
        result["exit_code"] = exit_code
        self._buf = ""
        self.finished.emit(result)
