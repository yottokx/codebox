# Codebox

Python スニペットをその場で実行・管理するデスクトップアプリ。

> 個人用の作業中リポジトリです。破壊的変更の可能性があります。

## 動作環境

- Python 3.12 以上
- Windows 11（他環境は未確認）

## インストール

```bash
git clone https://github.com/yourname/codebox.git
cd codebox
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 起動

```bash
python main.py
```

## 主な機能

- Python スニペットの作成・編集・実行
- コンポジション（スニペットの組み合わせ）
- スクラッチパッド（コードをその場で実行）
- 仮想環境の切り替え・パッケージ管理
- プロキシ設定（パスワードはマスターパスワードで暗号化保存）

## ライセンス

MIT License — 詳細は [LICENSE.txt](LICENSE.txt) を参照。

サードパーティライブラリのライセンスは [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt) を参照。
