"""datetime モジュールの型シリアライザ。

対応型:
  - datetime.datetime  → ISO 8601 文字列 (タイムゾーン情報を保持)
  - datetime.date      → ISO 8601 日付文字列
  - datetime.time      → ISO 8601 時刻文字列
  - datetime.timedelta → 総秒数 (float)
"""
from __future__ import annotations

import datetime

from . import register

# datetime は date のサブクラスなので datetime を先に登録する
# (MRO ルックアップで datetime が date より先にマッチするため順序は問わないが
#  "type" キーが別なので問題ない)


@register(datetime.datetime)
class DatetimeSerializer:
    @staticmethod
    def serialize(value: datetime.datetime) -> dict:
        return {"type": "datetime", "value": value.isoformat()}

    @staticmethod
    def deserialize(data: dict) -> datetime.datetime:
        return datetime.datetime.fromisoformat(data["value"])


@register(datetime.date)
class DateSerializer:
    @staticmethod
    def serialize(value: datetime.date) -> dict:
        return {"type": "date", "value": value.isoformat()}

    @staticmethod
    def deserialize(data: dict) -> datetime.date:
        return datetime.date.fromisoformat(data["value"])


@register(datetime.time)
class TimeSerializer:
    @staticmethod
    def serialize(value: datetime.time) -> dict:
        return {"type": "time", "value": value.isoformat()}

    @staticmethod
    def deserialize(data: dict) -> datetime.time:
        return datetime.time.fromisoformat(data["value"])


@register(datetime.timedelta)
class TimedeltaSerializer:
    @staticmethod
    def serialize(value: datetime.timedelta) -> dict:
        return {"type": "timedelta", "value": value.total_seconds()}

    @staticmethod
    def deserialize(data: dict) -> datetime.timedelta:
        return datetime.timedelta(seconds=data["value"])
