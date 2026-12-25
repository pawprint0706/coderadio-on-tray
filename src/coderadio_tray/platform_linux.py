from __future__ import annotations

import os

from PySide6.QtCore import SLOT, QObject, Qt, Signal, Slot

_PORTAL_SERVICE = "org.freedesktop.portal.Desktop"
_PORTAL_PATH = "/org/freedesktop/portal/desktop"
_SETTINGS_INTERFACE = "org.freedesktop.portal.Settings"
_APPEARANCE = "org.freedesktop.appearance"
_COLOR_SCHEME = "color-scheme"
_COLOR_SCHEMES = {1: Qt.ColorScheme.Dark, 2: Qt.ColorScheme.Light}


def is_gnome_desktop() -> bool:
    return "gnome" in os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":")


class GnomeAppearance(QObject):
    changed = Signal()

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        # QtDBus is not required on the other platforms.
        from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher

        self.scheme: Qt.ColorScheme | None = None
        self._received_change = False
        bus = QDBusConnection.sessionBus()
        bus.connect(
            _PORTAL_SERVICE,
            _PORTAL_PATH,
            _SETTINGS_INTERFACE,
            "SettingChanged",
            self,
            SLOT("_setting_changed(QString,QString,QDBusVariant)"),
        )
        request = QDBusMessage.createMethodCall(
            _PORTAL_SERVICE, _PORTAL_PATH, _SETTINGS_INTERFACE, "Read"
        )
        request.setArguments([_APPEARANCE, _COLOR_SCHEME])
        watcher = QDBusPendingCallWatcher(bus.asyncCall(request, 1000), self)
        watcher.finished.connect(self._initial_setting)

    def _initial_setting(self, watcher) -> None:
        if not self._received_change and not watcher.isError():
            (value,) = watcher.reply().arguments()
            self._set_scheme(value)
        watcher.deleteLater()

    @Slot(str, str, "QDBusVariant")
    def _setting_changed(self, namespace: str, key: str, value: object) -> None:
        if (namespace, key) == (_APPEARANCE, _COLOR_SCHEME):
            self._received_change = True
            self._set_scheme(value)

    def _set_scheme(self, value: object) -> None:
        from PySide6.QtDBus import QDBusVariant

        # Settings.Read may wrap the value in two variants.
        while isinstance(value, QDBusVariant):
            value = value.variant()
        scheme = _COLOR_SCHEMES.get(value) if isinstance(value, int) else None
        if self.scheme != scheme:
            self.scheme = scheme
            self.changed.emit()
