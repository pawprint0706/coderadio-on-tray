from __future__ import annotations

import sys
from unittest.mock import patch

import pytest
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, QPoint, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeyEvent, QPalette
from PySide6.QtWidgets import QComboBox, QLabel, QStyle, QStyleOptionButton

from coderadio_tray.config import AppConfig
from coderadio_tray.ui.popup import TrayPopup


def _png_bytes() -> bytes:
    image = QImage(24, 24, QImage.Format.Format_ARGB32)
    image.fill(QColor("#336699"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    return bytes(buffer.data())


@pytest.fixture
def gnome_appearance(monkeypatch, qapp):
    class Appearance(QObject):
        changed = Signal()
        scheme = Qt.ColorScheme.Dark

    appearance = Appearance()
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    monkeypatch.setattr(QGuiApplication, "platformName", lambda: "wayland")
    monkeypatch.setattr("coderadio_tray.ui.popup.GnomeAppearance", lambda _parent: appearance)
    return appearance


def test_gnome_popup_applies_appearance_to_window_and_controls(qapp, gnome_appearance):
    popup = TrayPopup()
    assert popup.palette().color(QPalette.ColorRole.Window).lightness() < 128
    assert popup._bitrate.palette().color(QPalette.ColorRole.Text).lightness() > 128

    gnome_appearance.scheme = Qt.ColorScheme.Light
    gnome_appearance.changed.emit()

    assert popup.palette().color(QPalette.ColorRole.Window).lightness() > 128
    assert popup._bitrate.palette().color(QPalette.ColorRole.Text).lightness() < 128


def test_popup_light_theme_sheet(qapp):
    popup = TrayPopup()
    popup._apply_theme(Qt.ColorScheme.Light)
    sheet = popup.styleSheet()
    assert "#ffffff" in sheet  # light background
    assert "#1f2328" in sheet  # dark text
    assert "#1e1e1e" not in sheet  # no dark bg
    assert "border-radius: 12px" in sheet
    assert "border: 1px solid" in sheet


def test_popup_dark_theme_sheet(qapp):
    popup = TrayPopup()
    popup._apply_theme(Qt.ColorScheme.Dark)
    sheet = popup.styleSheet()
    assert "#1e1e1e" in sheet  # dark background
    assert "#f0f0f0" in sheet  # light text
    assert "border-radius: 12px" in sheet
    assert "#5a5a5a" in sheet  # stronger outer border


def test_dark_checkbox_keeps_dark_fill_and_shows_a_checkmark(qapp):
    popup = TrayPopup()
    popup._apply_theme(Qt.ColorScheme.Dark)
    popup.show_settings_page()
    checkbox = popup._show_album_art

    for checked in (False, True):
        checkbox.setChecked(checked)
        option = QStyleOptionButton()
        checkbox.initStyleOption(option)
        bounds = checkbox.style().subElementRect(
            QStyle.SubElement.SE_CheckBoxIndicator, option, checkbox
        )
        image = checkbox.grab(bounds).toImage()
        assert not image.isNull()
        # Sample the fill and mark, not the backdrop outside the rounded frame.
        inset = image.width() // 5
        pixels = image.rect().adjusted(inset, inset, -inset, -inset)
        bright = sum(
            image.pixelColor(x, y).lightness() > 190
            for y in range(pixels.top(), pixels.bottom() + 1)
            for x in range(pixels.left(), pixels.right() + 1)
        )
        assert bool(bright) == checked
        assert bright < pixels.width() * pixels.height() / 3


def test_popup_uses_rounded_panel_shell(qapp):
    popup = TrayPopup()
    assert popup.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert popup._panel.objectName() == "panel"
    assert popup._panel.graphicsEffect() is not None


def test_popup_set_playing_toggles_button_label(qapp):
    popup = TrayPopup()
    popup.set_playing(True)
    assert popup._play_btn.text() == "Pause"
    popup.set_playing(False)
    assert popup._play_btn.text() == "Play"


def test_popup_volume_label_updates(qapp):
    popup = TrayPopup()
    popup.set_volume(42)
    assert popup._vol_label.text() == "42%"


def test_popup_displays_album_art_above_track(qapp):
    popup = TrayPopup()
    popup.set_album_art_visible(True)
    popup.set_album_art(_png_bytes())

    assert popup._album_art.pixmap() is not None
    assert not popup._album_art.isHidden()
    assert popup._playback_page.layout().indexOf(
        popup._album_art
    ) < popup._playback_page.layout().indexOf(popup._track)

    popup.set_album_art_visible(False)
    assert popup._album_art.isHidden()


@pytest.mark.parametrize("data", [None, b"not-an-image"])
def test_popup_shows_placeholder_when_album_art_cannot_be_displayed(qapp, data):
    popup = TrayPopup()
    popup.set_album_art_visible(True)

    popup.set_album_art(data)

    assert not popup._album_art.isHidden()
    assert popup._album_art.pixmap().isNull()
    assert popup._album_art.text() == "No Album Art"


def test_popup_listener_count_and_visibility(qapp):
    popup = TrayPopup()
    popup.set_listener_count(1234)
    popup.set_listener_count_visible(True)

    assert popup._listeners.text() == "Listeners: 1,234"
    assert not popup._listeners.isHidden()
    popup.set_listener_count_visible(False)
    assert popup._listeners.isHidden()


def test_popup_switches_between_playback_and_settings_pages(qapp):
    popup = TrayPopup()

    popup.show_settings_page()
    assert popup._pages.currentWidget() is popup._settings_page
    popup.show_playback_page()
    assert popup._pages.currentWidget() is popup._playback_page


def test_popup_settings_use_equal_side_margins_and_put_updates_below_tray_action(monkeypatch, qapp):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    popup = TrayPopup()
    layout = popup._settings_page.layout()
    margins = layout.contentsMargins()

    assert margins.left() == margins.right()
    assert layout.indexOf(popup._notify_updates) == layout.indexOf(popup._tray_click_action) + 1


def test_popup_settings_round_trip_without_initial_signal(monkeypatch, qapp):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    popup = TrayPopup()
    emitted: list[dict] = []
    popup.settings_changed.connect(emitted.append)
    config = AppConfig(
        auto_start_login=True,
        auto_play=False,
        notify_updates=False,
        show_album_art=False,
        show_listener_count=False,
        tray_click_action="popup",
    )

    popup.set_settings(config)

    assert emitted == []
    assert popup._auto_start_login.isChecked()
    assert not popup._auto_play.isChecked()
    assert popup._tray_click_action.currentData() == "popup"

    popup._show_album_art.setChecked(True)
    assert emitted[-1]["show_album_art"] is True
    assert emitted[-1]["tray_click_action"] == "popup"


def test_gnome_settings_do_not_offer_or_change_tray_click_action(qapp, gnome_appearance):
    popup = TrayPopup()
    emitted: list[dict] = []
    popup.settings_changed.connect(emitted.append)

    popup.set_settings(AppConfig(tray_click_action="popup"))
    assert not popup._settings_page.findChildren(QComboBox)
    assert all(
        label.text() != "Tray / menu-bar left click"
        for label in popup._settings_page.findChildren(QLabel)
    )

    popup._show_album_art.setChecked(False)
    assert emitted[-1]["show_album_art"] is False
    assert "tray_click_action" not in emitted[-1]


@pytest.mark.parametrize("settings_page", [False, True])
def test_close_hides_window_without_quitting(qapp, settings_page):
    popup = TrayPopup()
    quit_requests: list[bool] = []
    popup.quit_clicked.connect(lambda: quit_requests.append(True))
    if settings_page:
        popup.show_settings_page()

    popup.popup_at(QPoint(200, 200))
    try:
        assert popup._close_btn.isVisible()
        popup._close_btn.click()
        assert not popup.isVisible()
        assert not popup.consume_auto_close_tail()
        assert quit_requests == []
    finally:
        popup.hide()


def test_popup_escape_hides(qapp):
    popup = TrayPopup()
    popup.popup_at(QPoint(200, 200))
    assert popup.isVisible()
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    popup.keyPressEvent(event)
    assert not popup.isVisible()


def test_popup_outside_click_hide_leaves_auto_close_tail(qapp):
    popup = TrayPopup()
    popup.popup_at(QPoint(200, 200))
    popup.hide()
    try:
        assert popup.consume_auto_close_tail()
    finally:
        popup.hide()


def test_popup_toggle_hide_clears_auto_close_tail(qapp):
    popup = TrayPopup()
    popup.popup_at(QPoint(200, 200))
    popup.hide_for_toggle()
    try:
        assert not popup.consume_auto_close_tail()
    finally:
        popup.hide()


def test_popup_stale_auto_close_tail_is_not_consumed(qapp):
    popup = TrayPopup()
    popup.popup_at(QPoint(200, 200))
    popup.hide()
    popup._auto_closed_at = 0.0
    try:
        assert not popup.consume_auto_close_tail()
    finally:
        popup.hide()


def test_wayland_popup_dismisses_on_focus_loss_unless_dropdown_is_open(monkeypatch, qapp):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setattr(QGuiApplication, "platformName", lambda: "wayland")
    popup = TrayPopup()
    popup.popup_at(QPoint(200, 200))
    try:
        popup._bitrate.showPopup()
        assert qapp.activePopupWidget() is not None
        qapp.sendEvent(popup, QEvent(QEvent.Type.WindowDeactivate))
        assert popup.isVisible()

        popup._bitrate.hidePopup()
        qapp.sendEvent(popup, QEvent(QEvent.Type.WindowDeactivate))
        assert not popup.isVisible()
    finally:
        popup.hide()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS-specific activation")
@patch("coderadio_tray.ui.popup.platform_mac.activate_app")
def test_popup_at_activates_the_macos_accessory_app(activate, qapp):
    popup = TrayPopup()
    popup.popup_at(QPoint(200, 200))
    try:
        activate.assert_called_once_with()
    finally:
        popup.hide()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS-specific mouse monitor")
def test_global_monitor_does_not_close_for_a_click_inside_the_panel(qapp):
    popup = TrayPopup()
    popup.popup_at(QPoint(200, 200))
    try:
        with patch(
            "coderadio_tray.ui.popup.QCursor.pos",
            return_value=popup._panel.mapToGlobal(popup._panel.rect().center()),
        ):
            popup._outside_clicked.emit()
        assert popup.isVisible()
    finally:
        popup.hide()
