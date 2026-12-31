import sys, os, re, json, time, traceback
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import Qt, QUrl, QTimer, QObject, Signal
from PySide6.QtGui import QAction, QKeySequence, QIcon
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                                QLineEdit, QPushButton, QTabWidget, QLabel, QMessageBox,
                                QStatusBar, QFileDialog)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile

APP_NAME = "FREEDOM"
DATA_DIR = Path(os.getenv("APPDATA", str(Path.home()))) / "FREEDOM"
STATE_FILE = DATA_DIR / "session_v5.json"
LOG_FILE = DATA_DIR / "error.log"
START_URL = "https://www.google.com"
HOTKEY_TEXT = "Ctrl+Alt+Space"

# Recognize "example.com" / "example.com/path" typed without a scheme.
DOMAIN_RE = re.compile(r"^[a-zA-Z0-9]([a-zA-Z0-9\-]*[a-zA-Z0-9])?(\.[a-zA-Z0-9\-]+)+(/.*)?$")
LOCAL_RE = re.compile(r"^(localhost|(\d{1,3}\.){3}\d{1,3})(:\d+)?(/.*)?$")


def resource_path(name):
    """Resolve a bundled resource both when run from source and when frozen by PyInstaller."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def log_exception(exc_type, exc_value, exc_tb):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            f.write("".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
    except Exception:
        pass


sys.excepthook = log_exception


def build_target_url(text):
    """Turn whatever the user typed in the address bar into a sane URL."""
    value = text.strip()
    if not value:
        return None
    if value.startswith(("http://", "https://", "file:", "about:")) or "://" in value:
        return value
    if " " not in value and (DOMAIN_RE.match(value) or LOCAL_RE.match(value)):
        return "https://" + value if not LOCAL_RE.match(value) else "http://" + value
    # Doesn't look like a URL -> treat it as a search query.
    return "https://www.google.com/search?q=" + quote(value)


class HotkeyBridge(QObject):
    toggle = Signal()


class BrowserPage(QWebEnginePage):
    """Lets target=_blank links and JS window.open() open in a new tab instead of silently failing."""
    def __init__(self, profile, main_window, parent=None):
        super().__init__(profile, parent)
        self._main_window = main_window

    def createWindow(self, _type):
        new_tab = self._main_window.add_tab(START_URL)
        return new_tab.page


class BrowserTab(QWidget):
    def __init__(self, profile, main_window, url=START_URL, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView(self)
        self.page = BrowserPage(profile, main_window, self.view)
        self.view.setPage(self.page)
        self.view.setUrl(QUrl(url))
        layout.addWidget(self.view)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME + " | Floating Workspace")
        icon_path = resource_path("freedom.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self.resize(820, 560)
        self.setMinimumSize(460, 320)
        self.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint |
                            Qt.WindowMinimizeButtonHint | Qt.WindowCloseButtonHint)
        self.setAttribute(Qt.WA_DeleteOnClose, False)

        # Persistent profile: without this QtWebEngine uses an in-memory (incognito-like)
        # profile and every login/cookie is lost as soon as the app closes.
        self.profile = QWebEngineProfile(APP_NAME + "Profile", self)
        self.profile.setPersistentStoragePath(str(DATA_DIR / "webdata"))
        self.profile.setCachePath(str(DATA_DIR / "cache"))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        self.profile.downloadRequested.connect(self.handle_download)

        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(9, 9, 9, 9)
        outer.setSpacing(7)

        top = QHBoxLayout()
        name = QLabel("FREEDOM  /  FLOATING WORKSPACE")
        name.setStyleSheet("font-size: 13px; font-weight: 800; letter-spacing: 1px;")
        top.addWidget(name)
        top.addStretch()
        self.pin = QPushButton("📌 Always on Top")
        self.pin.setCheckable(True)
        self.pin.setChecked(True)
        self.pin.clicked.connect(self.set_topmost)
        top.addWidget(self.pin)
        hide_btn = QPushButton("إخفاء")
        hide_btn.clicked.connect(self.hide)
        top.addWidget(hide_btn)
        outer.addLayout(top)

        nav = QHBoxLayout()
        self.add_nav_button(nav, "‹", lambda: self.current_view() and self.current_view().back())
        self.add_nav_button(nav, "›", lambda: self.current_view() and self.current_view().forward())
        self.add_nav_button(nav, "⟳", lambda: self.current_view() and self.current_view().reload())
        self.address = QLineEdit()
        self.address.setPlaceholderText("اكتب رابط الموقع أو عبارة بحث...")
        self.address.returnPressed.connect(self.navigate)
        nav.addWidget(self.address, 1)
        self.add_nav_button(nav, "فتح", self.navigate)
        outer.addLayout(nav)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.sync_address)
        outer.addWidget(self.tabs, 1)

        bottom = QHBoxLayout()
        self.add_nav_button(bottom, "+ تبويب", lambda: self.add_tab(START_URL))
        self.add_nav_button(bottom, "نسخ", self.copy_selection)
        self.add_nav_button(bottom, "لصق", self.paste_clipboard)
        self.add_nav_button(bottom, "إعدادات الشبكة", lambda: self.open_settings("ms-settings:network"))
        self.add_nav_button(bottom, "إعدادات Windows", lambda: self.open_settings("ms-settings:"))
        bottom.addStretch()
        outer.addLayout(bottom)

        self.setCentralWidget(root)
        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage(f"اختصار الإظهار/الإخفاء: {HOTKEY_TEXT}")

        self.restore_session()
        if self.tabs.count() == 0:
            self.add_tab(START_URL)

        self.autosave = QTimer(self)
        self.autosave.timeout.connect(self.save_session)
        self.autosave.start(5000)

        self.setStyleSheet("""
            QMainWindow, QWidget { background: #101827; color: #f4f6fb; }
            QLineEdit { background: #202c40; color: white; padding: 8px; border: 1px solid #3b4a63; border-radius: 6px; }
            QPushButton { background: #26364e; color: white; padding: 7px 10px; border: 1px solid #40516d; border-radius: 6px; }
            QPushButton:hover { background: #344968; }
            QTabWidget::pane { border: 1px solid #35445b; }
            QTabBar::tab { background: #202c40; padding: 8px 11px; }
            QTabBar::tab:selected { background: #344968; }
            QStatusBar { color: #bdc8d8; }
        """)

    def add_nav_button(self, layout, label, callback):
        button = QPushButton(label)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def add_tab(self, url):
        tab = BrowserTab(self.profile, self, url)
        idx = self.tabs.addTab(tab, "تبويب جديد")
        self.tabs.setCurrentIndex(idx)
        tab.view.urlChanged.connect(lambda q, v=tab.view: self.update_address(v, q))
        tab.view.titleChanged.connect(lambda title, v=tab.view: self.update_title(v, title))
        self.save_session()
        return tab

    def current_view(self):
        tab = self.tabs.currentWidget()
        return tab.view if tab else None

    def navigate(self):
        target = build_target_url(self.address.text())
        if target and self.current_view():
            self.current_view().setUrl(QUrl(target))

    def sync_address(self, _):
        if self.current_view():
            self.address.setText(self.current_view().url().toString())

    def update_address(self, view, url):
        if view is self.current_view():
            self.address.setText(url.toString())
        self.save_session()

    def update_title(self, view, title):
        idx = self.tabs.indexOf(view.parentWidget())
        if idx >= 0:
            self.tabs.setTabText(idx, (title or "تبويب")[:22])

    def close_tab(self, idx):
        if self.tabs.count() == 1:
            self.current_view().setUrl(QUrl(START_URL))
            return
        widget = self.tabs.widget(idx)
        self.tabs.removeTab(idx)
        widget.deleteLater()
        self.save_session()

    def set_topmost(self, checked):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, checked)
        self.pin.setText("📌 Always on Top" if checked else "تثبيت بالأعلى")
        self.show()
        self.raise_()
        self.activateWindow()

    def toggle_visibility(self):
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def copy_selection(self):
        view = self.current_view()
        if view:
            view.triggerPageAction(QWebEnginePage.WebAction.Copy)

    def paste_clipboard(self):
        view = self.current_view()
        if view:
            view.triggerPageAction(QWebEnginePage.WebAction.Paste)

    def open_settings(self, uri):
        try:
            os.startfile(uri)
        except Exception as exc:
            QMessageBox.warning(self, "تعذر الفتح", str(exc))

    def handle_download(self, download):
        suggested = download.downloadFileName() if hasattr(download, "downloadFileName") else "download"
        path, _ = QFileDialog.getSaveFileName(self, "حفظ الملف", suggested)
        if path:
            download.setDownloadDirectory(os.path.dirname(path))
            download.setDownloadFileName(os.path.basename(path))
            download.accept()
        else:
            download.cancel()

    def save_session(self):
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            urls = [self.tabs.widget(i).view.url().toString() for i in range(self.tabs.count())]
            STATE_FILE.write_text(json.dumps({"urls": urls, "active": self.tabs.currentIndex()},
                                             ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def restore_session(self):
        try:
            if not STATE_FILE.exists():
                return
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            for url in data.get("urls", [])[:12]:
                if isinstance(url, str) and url.startswith(("http://", "https://")):
                    self.add_tab(url)
            if self.tabs.count():
                self.tabs.setCurrentIndex(min(max(0, int(data.get("active", 0))), self.tabs.count() - 1))
        except Exception:
            pass

    def closeEvent(self, event):
        self.save_session()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    icon_path = resource_path("freedom.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    window = MainWindow()
    window.show()

    bridge = HotkeyBridge()
    bridge.toggle.connect(window.toggle_visibility)

    # Register ONE global hotkey via the `keyboard` package. A local Qt QAction shortcut
    # is only added as a fallback when the global hook fails to register (e.g. blocked by
    # the OS) - registering both at once double-fires on every press and cancels itself out.
    global_hotkey_ok = False
    try:
        import keyboard
        keyboard.add_hotkey("ctrl+alt+space", lambda: bridge.toggle.emit())
        global_hotkey_ok = True
    except Exception:
        global_hotkey_ok = False

    if not global_hotkey_ok:
        local_shortcut = QAction(window)
        local_shortcut.setShortcut(QKeySequence(HOTKEY_TEXT))
        local_shortcut.triggered.connect(window.toggle_visibility)
        window.addAction(local_shortcut)
        window.statusBar().showMessage(
            f"تعذر تسجيل اختصار عام بالنظام؛ {HOTKEY_TEXT} يعمل فقط والنافذة مركّزة.")

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
