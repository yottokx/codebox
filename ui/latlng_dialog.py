"""
LatLngPickerDialog — 地図上で緯度経度を選択するダイアログ。

QWebEngineView + Leaflet + 国土地理院タイルを使用。
地図プロバイダは MAP_PROVIDERS に追加することで差し替え可能。

国土地理院コンテンツ利用規約:
  https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html

注意: このダイアログは exec() ではなく show() + ApplicationModal で開くこと。
QWebEngineView を含むダイアログを exec() の中で子として開くと、
ネストしたイベントループ内で WebEngine が動作できずクラッシュする。
"""
from __future__ import annotations

from PySide6.QtCore import QObject, Slot
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QSizePolicy, QMessageBox,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
from PySide6.QtWebChannel import QWebChannel
from .theme import FG2, BASE_STYLE

_APP_NAME = "Codebox"

# ---------------------------------------------------------------------------
# モジュールレベルの共有プロファイル
# ---------------------------------------------------------------------------
# QWebEngineProfile をダイアログのたびに生成・破棄すると非同期クリーンアップ中に
# クラッシュする既知問題があるため、アプリ終了まで保持する。
_shared_profile: QWebEngineProfile | None = None


def _get_profile() -> QWebEngineProfile:
    global _shared_profile
    if _shared_profile is None:
        _shared_profile = QWebEngineProfile("codebox_map")  # 親なし永続プロファイル
        ua = _shared_profile.httpUserAgent()
        if _APP_NAME not in ua:
            _shared_profile.setHttpUserAgent(f"{ua} {_APP_NAME}/1.0")
    return _shared_profile


# ---------------------------------------------------------------------------
# マッププロバイダ定義
# ---------------------------------------------------------------------------
# 将来のローカライズ対応のため、プロバイダをこの辞書に追加するだけで差し替え可能。
# キー: 識別子 (DB 保存用), 値: {label, tiles, attribution, max_zoom}
MAP_PROVIDERS: dict[str, dict] = {
    "gsi_pale": {
        "label": "国土地理院 淡色地図",
        "tiles": "https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png",
        "attribution": (
            '<a href="https://maps.gsi.go.jp/development/ichiran.html"'
            ' target="_blank">国土地理院</a>'
        ),
        "max_zoom": 18,
    },
}
_DEFAULT_PROVIDER = "gsi_pale"

# デフォルト中心座標・ズームレベル (東京)
_DEFAULT_LAT  =  35.6812
_DEFAULT_LNG  = 139.7671
_DEFAULT_ZOOM = 10

# DB キー (外部から参照可)
KEY_DEFAULT_LATLNG = "default_latlng"

# ---------------------------------------------------------------------------
# HTML テンプレート
# ---------------------------------------------------------------------------
_HTML_TEMPLATE = """\
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1.0">
  <link rel="stylesheet"
        href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
  <style>
    html, body { margin:0; padding:0; height:100%; background:#1e1e2e; }
    #map { width:100%; height:100%; }
  </style>
</head>
<body>
<div id="map"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
  (function () {
    var initLat  = $INIT_LAT$;
    var initLng  = $INIT_LNG$;
    var hasInit  = $HAS_INIT$;
    var map = L.map('map').setView([initLat, initLng], $ZOOM$);
    L.tileLayer('$TILE_URL$', {
      attribution: '$ATTRIBUTION$',
      maxZoom: $MAX_ZOOM$
    }).addTo(map);
    var marker = null;
    if (hasInit) {
      marker = L.marker([initLat, initLng]).addTo(map);
    }
    var bridge = null;
    new QWebChannel(qt.webChannelTransport, function (channel) {
      bridge = channel.objects.bridge;
    });
    map.on('click', function (e) {
      var lat = e.latlng.lat;
      var lng = e.latlng.lng;
      if (marker) { marker.setLatLng(e.latlng); }
      else         { marker = L.marker(e.latlng).addTo(map); }
      if (bridge) bridge.coordsChanged(lat, lng);
    });
  })();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# QWebChannel ブリッジ
# ---------------------------------------------------------------------------
class _MapBridge(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._callback = None  # callable(lat: float, lng: float)

    def set_callback(self, fn) -> None:
        self._callback = fn

    @Slot(float, float)
    def coordsChanged(self, lat: float, lng: float) -> None:  # noqa: N802
        if self._callback:
            self._callback(lat, lng)


# ---------------------------------------------------------------------------
# ダイアログ
# ---------------------------------------------------------------------------
class LatLngPickerDialog(QDialog):
    """地図上でクリックして緯度経度を選択するダイアログ。

    Parameters
    ----------
    init_latlng:
        初期マーカー位置。None の場合は設定値またはデフォルト(東京)を中心に表示する。
    zoom:
        初期ズームレベル。
    provider_key:
        MAP_PROVIDERS のキー。将来のプロバイダ差し替えに使用。

    使い方:
        # exec() ではなく show() + ApplicationModal で開くこと。
        dlg = LatLngPickerDialog(parent=None)
        dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
        self._latlng_dlg = dlg  # GC 防止
        dlg.accepted.connect(lambda: ...)
        dlg.finished.connect(lambda _: setattr(self, '_latlng_dlg', None))
        dlg.show()
    """

    def __init__(
        self,
        init_latlng: tuple[float, float] | None = None,
        zoom: int = _DEFAULT_ZOOM,
        provider_key: str = _DEFAULT_PROVIDER,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("緯度経度を選択")
        self.setMinimumSize(720, 540)
        self.setStyleSheet(BASE_STYLE)

        self._result: tuple[float, float] | None = init_latlng
        self._zoom = zoom

        # 中心座標を決定
        if init_latlng:
            self._center = init_latlng
            self._has_init = True
        else:
            import db as _db
            raw = _db.get_setting(KEY_DEFAULT_LATLNG)
            if raw:
                try:
                    parts = raw.split(",")
                    self._center = (float(parts[0]), float(parts[1]))
                except Exception:
                    self._center = (_DEFAULT_LAT, _DEFAULT_LNG)
            else:
                self._center = (_DEFAULT_LAT, _DEFAULT_LNG)
            self._has_init = False

        # 共有プロファイル + ページ (ページはダイアログの子として管理)
        page = QWebEnginePage(_get_profile(), self)

        # QWebChannel ブリッジ登録
        self._bridge = _MapBridge(self)
        self._bridge.set_callback(self._on_coords_changed)
        self._channel = QWebChannel(page)
        self._channel.registerObject("bridge", self._bridge)
        page.setWebChannel(self._channel)

        self._view = QWebEngineView(self)
        self._view.setPage(page)
        self._view.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        # ── レイアウト ────────────────────────────────────────────────────
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 8)
        root.setSpacing(4)

        # プロバイダ選択バー
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(8, 6, 8, 2)
        top_bar.setSpacing(8)
        top_bar.addWidget(QLabel("地図:"))

        self._provider_combo = QComboBox()
        for key, info in MAP_PROVIDERS.items():
            self._provider_combo.addItem(info["label"], key)
        idx = self._provider_combo.findData(provider_key)
        if idx >= 0:
            self._provider_combo.setCurrentIndex(idx)
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        top_bar.addWidget(self._provider_combo)
        top_bar.addStretch()

        terms_lbl = QLabel(
            '<a href="https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html"'
            ' style="color:#89b4fa; font-size:9pt;">国土地理院コンテンツ利用規約</a>'
        )
        terms_lbl.setOpenExternalLinks(True)
        top_bar.addWidget(terms_lbl)
        root.addLayout(top_bar)

        root.addWidget(self._view, stretch=1)

        # 座標表示 & ボタン行
        bot_bar = QHBoxLayout()
        bot_bar.setContentsMargins(8, 2, 8, 0)
        bot_bar.setSpacing(8)

        self._coord_lbl = QLabel("地図をクリックして座標を選択してください")
        self._coord_lbl.setStyleSheet(f"color:{FG2}; font-size:9pt;")
        bot_bar.addWidget(self._coord_lbl, stretch=1)

        self._ok_btn = QPushButton("OK")
        self._ok_btn.setObjectName("run_btn")
        self._ok_btn.setFixedWidth(72)
        self._ok_btn.clicked.connect(self._on_ok)
        cancel_btn = QPushButton("キャンセル")
        cancel_btn.setFixedWidth(80)
        cancel_btn.clicked.connect(self.reject)
        bot_bar.addWidget(self._ok_btn)
        bot_bar.addWidget(cancel_btn)
        root.addLayout(bot_bar)

        if init_latlng:
            self._coord_lbl.setText(
                f"緯度: {init_latlng[0]:.6f}  経度: {init_latlng[1]:.6f}"
            )

        self._load_map()

    # ------------------------------------------------------------------
    def _current_provider(self) -> dict:
        key = self._provider_combo.currentData() or _DEFAULT_PROVIDER
        return MAP_PROVIDERS.get(key, MAP_PROVIDERS[_DEFAULT_PROVIDER])

    def _load_map(self) -> None:
        p = self._current_provider()
        lat, lng = self._center
        attribution_js = p["attribution"].replace("\\", "\\\\").replace("'", "\\'")
        html = (
            _HTML_TEMPLATE
            .replace("$INIT_LAT$",    str(lat))
            .replace("$INIT_LNG$",    str(lng))
            .replace("$HAS_INIT$",    "true" if self._has_init else "false")
            .replace("$ZOOM$",        str(self._zoom))
            .replace("$TILE_URL$",    p["tiles"])
            .replace("$ATTRIBUTION$", attribution_js)
            .replace("$MAX_ZOOM$",    str(p["max_zoom"]))
        )
        self._view.setHtml(html, "https://localhost/")

    def _on_provider_changed(self) -> None:
        if self._result:
            self._center = self._result
            self._has_init = True
        self._load_map()

    def _on_coords_changed(self, lat: float, lng: float) -> None:
        self._result = (lat, lng)
        self._coord_lbl.setText(f"緯度: {lat:.6f}  経度: {lng:.6f}")

    def _on_ok(self) -> None:
        if self._result is None:
            QMessageBox.warning(
                self, "座標未選択",
                "地図をクリックして座標を選択してください。"
            )
            return
        self.accept()

    def accept(self) -> None:
        super().accept()
        self.deleteLater()

    def reject(self) -> None:
        super().reject()
        self.deleteLater()

    def result_latlng(self) -> tuple[float, float] | None:
        """選択された (lat, lng) を返す。キャンセルまたは未選択時は None。"""
        return self._result
