from app_paths import DATA_DIR
import sys

from PySide6.QtCore import Qt, QTimer, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QComboBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QPlainTextEdit,
    QTabWidget,
    QCheckBox,
)

from engine_manager import EngineManager
from engine_worker import EngineWorker
from config_manager import ConfigManager
from network_analyzer import NetworkAnalyzer
from network_monitor import NetworkMonitor
from diagnostics import run_diagnostics


STYLE = """
QMainWindow, QWidget {
    background-color: #111827;
    color: #e5e7eb;
    font-family: Segoe UI;
    font-size: 13px;
}
QPushButton {
    background-color: #243247;
    border: 1px solid #374151;
    border-radius: 8px;
    padding: 10px 18px;
}
QPushButton:hover {
    background-color: #374151;
}
QPushButton:disabled {
    color: #64748b;
}
QComboBox, QPlainTextEdit, QTableWidget {
    background-color: #1c2636;
    border: 1px solid #374151;
    border-radius: 6px;
    padding: 6px;
}
QHeaderView::section {
    background-color: #243247;
    color: #cbd5e1;
    padding: 9px;
    border: none;
}
QTabWidget::pane {
    border: 1px solid #374151;
}
QTabBar::tab {
    background-color: #1c2636;
    padding: 12px 18px;
}
QTabBar::tab:selected {
    background-color: #2563eb;
}
"""


class DiagnosticsWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            self.completed.emit(run_diagnostics())
        except Exception as error:
            self.failed.emit(str(error))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.engine = EngineManager()

        from session_recovery import recover_previous_session
        import logging

        try:
            from driver_recovery import recover_orphan_driver
            from PySide6.QtWidgets import QMessageBox

            def confirm_recovery():
                return (
                    QMessageBox.question(
                        self,
                        "NetworkAccess",
                        "Обнаружен оставшийся драйвер NetworkAccess. "
                        "Закройте другие программы, использующие WinDivert. "
                        "Восстановить сетевое соединение?",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No,
                    )
                    == QMessageBox.StandardButton.Yes
                )

            if recover_orphan_driver(self.engine, confirm_recovery):
                recover_previous_session(self.engine)

        except Exception:
            logging.exception("Startup session recovery failed")

        self.config = ConfigManager()
        self.analyzer = NetworkAnalyzer()
        self.monitor = NetworkMonitor()
        from auto_switch_controller import AutoSwitchController

        self.monitor.auto_switch = AutoSwitchController(self.engine)

        self.worker = None
        self.last_cycle = 0

        self.setWindowTitle("NetworkAccess v0.6")
        self.resize(800, 700)
        self.setMinimumSize(680, 580)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.build_home()
        self.build_diagnostics()
        self.build_profiles()
        self.build_logs()
        self.build_settings()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_status)
        self.timer.start(1000)

        self.write_log("NetworkAccess запущен")
        self.refresh_status()

    def build_home(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(25, 20, 25, 20)

        title = QLabel("NetworkAccess")
        title.setStyleSheet("font-size: 30px; font-weight: bold;")
        layout.addWidget(title)

        subtitle = QLabel("Управление сетевым соединением")
        subtitle.setStyleSheet("color: #94a3b8;")
        layout.addWidget(subtitle)

        layout.addSpacing(15)

        self.mode_label = QLabel("ТЕСТОВЫЙ РЕЖИМ")
        self.mode_label.setAlignment(Qt.AlignCenter)
        self.mode_label.setStyleSheet("color: #fbbf24; font-weight: bold;")
        layout.addWidget(self.mode_label)
        self.mode_label.hide()

        self.power_button = QPushButton("⏻")
        self.power_button.setFixedSize(130, 130)
        self.power_button.clicked.connect(self.toggle_engine)

        layout.addWidget(self.power_button, alignment=Qt.AlignCenter)

        self.status_label = QLabel("Отключено")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("font-size: 24px; font-weight: bold;")
        layout.addWidget(self.status_label)

        self.uptime_label = QLabel("Время работы: 0 сек.")
        self.uptime_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.uptime_label)

        layout.addSpacing(10)

        profile = self.config.get_active_profile()

        self.active_label = QLabel("Активный профиль: " + profile["name"])
        self.active_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.active_label)

        self.home_table = QTableWidget(5, 2)
        self.home_table.setHorizontalHeaderLabels(["Ресурс", "Состояние"])
        self.prepare_table(self.home_table)

        self.hosts = ["google.com", "youtube.com", "discord.com", "ya.ru"]

        for row, host in enumerate(self.hosts):
            self.home_table.setItem(row, 0, QTableWidgetItem(host))
            self.home_table.setItem(row, 1, QTableWidgetItem("Не проверено"))

        layout.addWidget(self.home_table)

        self.check_button = QPushButton("Проверить соединение")
        self.check_button.clicked.connect(self.start_diagnostics)
        layout.addWidget(self.check_button)

        self.tabs.addTab(page, "Главная")

    def build_diagnostics(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        self.details_table = QTableWidget(0, 7)
        self.details_table.setHorizontalHeaderLabels(
            ["Ресурс", "DNS", "TCP", "TLS", "HTTP", "Время, мс", "Результат"]
        )

        self.prepare_table(self.details_table)
        layout.addWidget(self.details_table)

        self.details_button = QPushButton("Запустить диагностику")
        self.details_button.clicked.connect(self.start_diagnostics)
        layout.addWidget(self.details_button)

        self.tabs.addTab(page, "Диагностика")

    def build_profiles(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        layout.addWidget(QLabel("Доступные профили"))

        self.profile_box = QComboBox()

        profiles = self.config.get_profiles()

        for profile_id, profile in profiles.items():
            if profile.get("enabled"):
                self.profile_box.addItem(profile["name"], profile_id)

        active = self.config.get_active_profile()["id"]
        index = self.profile_box.findData(active)

        if index >= 0:
            self.profile_box.setCurrentIndex(index)

        layout.addWidget(self.profile_box)

        self.profile_description = QPlainTextEdit()
        self.profile_description.setReadOnly(True)
        layout.addWidget(self.profile_description)

        self.profile_box.currentIndexChanged.connect(self.show_profile)

        self.profile_select_button = QPushButton("Выбрать профиль")
        self.profile_select_button.clicked.connect(self.select_profile)
        layout.addWidget(self.profile_select_button)

        self.show_profile()

        self.tabs.addTab(page, "Профили")

    def build_logs(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(2000)

        layout.addWidget(self.log_view)

        button = QPushButton("Очистить окно журнала")
        button.clicked.connect(self.log_view.clear)
        layout.addWidget(button)

        self.tabs.addTab(page, "Журнал")

    def build_settings(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        self.monitor_box = QCheckBox("Автоматический мониторинг соединения")

        self.monitor_box.toggled.connect(self.toggle_monitor)

        layout.addWidget(self.monitor_box)

        layout.addWidget(QLabel("Интервал мониторинга: 60 секунд"))

        layout.addWidget(QLabel("Сетевое ядро NetworkAccess v0.6"))

        layout.addStretch()

        self.tabs.addTab(page, "Настройки")

    def prepare_table(self, table):
        table.verticalHeader().setVisible(False)

        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        table.setEditTriggers(QTableWidget.NoEditTriggers)

    def operation_busy(self):
        worker = getattr(self, "engine_worker", None)
        controller = getattr(self.monitor, "auto_switch", None)
        return bool(
            getattr(self, "_pending_action", None)
            or (worker is not None and worker.isRunning())
            or (controller is not None and controller.lock.locked())
        )

    def set_operation_controls(self, busy):
        enabled = not busy and not getattr(self, "_closing", False)
        diagnostic_busy = self.worker is not None and self.worker.isRunning()
        self.power_button.setEnabled(enabled)
        for name in ("home_profile", "profile_box", "profile_select_button"):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setEnabled(enabled)
        for name in ("check_button", "details_button", "monitor_box"):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setEnabled(enabled and not diagnostic_busy)

    def toggle_engine(self):
        if getattr(self, "_closing", False) or self.operation_busy():
            return

        if self.worker and self.worker.isRunning():
            self.write_log("Дождитесь завершения диагностики")
            return

        if self.monitor.is_running():
            action = "stop"
            self.monitor.stop_event.set()
        else:
            action = "stop" if self.engine.is_running() else "start"

        self._pending_action = action
        self.set_operation_controls(True)
        self.timer.stop()

        self.status_label.setText("Запуск..." if action == "start" else "Остановка...")

        self.execute_pending_action()

    def execute_pending_action(self):
        action = getattr(self, "_pending_action", None)

        if action is None or getattr(self, "_closing", False):
            self._pending_action = None
            return

        if self.monitor.is_running():
            self.monitor.stop_event.set()
            QTimer.singleShot(500, self.execute_pending_action)
            return

        if not self.engine.lock.acquire(blocking=False):
            QTimer.singleShot(500, self.execute_pending_action)
            return

        self.engine.lock.release()

        self.engine_worker = EngineWorker(self.engine, action, self)

        self.engine_worker.completed.connect(self.engine_operation_completed)

        self.engine_worker.finished.connect(self.engine_operation_finished)

        self._pending_action = None
        self.engine_worker.start()

    def engine_operation_completed(self, action, success, error):
        if success:
            self.write_log(
                "Запуск выполнен" if action == "start" else "Остановка выполнена"
            )
            if action == "start" and self.engine.dns.warning:
                self.write_log(self.engine.dns.warning)
            if action == "start" and getattr(self.engine, "scan_completed_in_start", False):
                self.write_log(f"Подбор завершён. Активный профиль: {self.engine.running_profile}")
                self.write_log("Если открытое во время подбора приложение не восстановило связь, переподключитесь.")
        else:
            # refresh_status should not append the same error a second time.
            self._shown_engine_error = error or "Ошибка операции"
            self.write_log(self._shown_engine_error)

    def engine_operation_finished(self):
        if getattr(self, "_closing", False):
            self.monitor.stop_event.set()
            return

        self.set_operation_controls(False)

        if self.engine.is_running():
            if not self.monitor.is_running():
                self.monitor.start()
        else:
            self.monitor.stop_event.set()

            self.last_cycle = self.monitor.cycles
            self.reset_resource_status()

        self.refresh_profile_lists()
        self.refresh_status()
        self.timer.start(1000)

    def refresh_status(self):
        if self.operation_busy():
            return
        if not self.engine.lock.acquire(blocking=False):
            return

        try:
            status = self.engine.get_status()
        finally:
            self.engine.lock.release()

        if status["running"]:
            self.status_label.setText("Подключено")

            self.power_button.setStyleSheet(
                "background: #14532d;"
                "color: #4ade80;"
                "border: 3px solid #22c55e;"
                "border-radius: 65px;"
                "font-size: 54px;"
            )
        else:
            self.status_label.setText("Отключено")

            self.power_button.setStyleSheet(
                "background: #1e293b;"
                "color: #94a3b8;"
                "border: 3px solid #475569;"
                "border-radius: 65px;"
                "font-size: 54px;"
            )

        self.uptime_label.setText(f"Время работы: {int(status['uptime'])} сек.")

        with self.monitor.lock:
            cycles = self.monitor.cycles
            results = list(self.monitor.last_results)

        if cycles != self.last_cycle:
            self.last_cycle = cycles
            self.display_results(results)

    def start_diagnostics(self):
        if self.operation_busy() or getattr(self, "_closing", False):
            return
        if self.monitor.is_running():
            self.write_log("Сначала отключите автоматический мониторинг")
            return

        if self.worker and self.worker.isRunning():
            return

        self.check_button.setEnabled(False)
        self.details_button.setEnabled(False)
        self.monitor_box.setEnabled(False)

        self.check_button.setText("Проверка...")

        self.write_log("Диагностика запущена")

        self.worker = DiagnosticsWorker()
        self.worker.completed.connect(self.display_results)
        self.worker.failed.connect(self.diagnostics_error)
        self.worker.finished.connect(self.diagnostics_finished)

        self.worker.start()

    def display_results(self, results):
        labels = {
            "AVAILABLE": "Доступен",
            "UNAVAILABLE": "Недоступен",
            "REDIRECT": "Перенаправление",
            "DNS_FAILURE": "Ошибка DNS",
            "TCP_FAILURE": "Ошибка TCP",
            "TLS_FAILURE": "Ошибка TLS",
            "HTTP_FAILURE": "Ошибка HTTP",
            "ACCESS_DENIED": "Доступ запрещён",
            "RATE_LIMIT": "Ограничение запросов",
            "SERVER_ERROR": "Ошибка сервера",
            "HTTP_ERROR": "Ошибка HTTP",
        }

        self.details_table.setRowCount(len(results))

        for row, result in enumerate(results):
            classification = self.analyzer.analyze(result)

            label = labels.get(classification, classification)

            values = [
                result["domain"],
                "OK" if result["dns_ok"] else "FAIL",
                "OK" if result["tcp_ok"] else "FAIL",
                "OK" if result["tls_ok"] else "FAIL",
                str(result["http_status"] or "-"),
                str(result["latency_ms"]),
                label,
            ]

            for column, value in enumerate(values):
                self.details_table.setItem(row, column, QTableWidgetItem(value))

            if result["domain"] in self.hosts:
                index = self.hosts.index(result["domain"])

                item = QTableWidgetItem(label)

                from PySide6.QtGui import QColor

                color = (
                    "#4ade80"
                    if classification in ("AVAILABLE", "REDIRECT")
                    else "#fbbf24"
                    if classification == "ACCESS_DENIED"
                    else "#f87171"
                )

                item.setForeground(QColor(color))
                self.home_table.setItem(index, 1, item)

        self.write_log("Диагностика завершена")

    def diagnostics_error(self, error):
        self.write_log("Ошибка: " + error)

    def diagnostics_finished(self):
        enabled = not self.operation_busy() and not getattr(self, "_closing", False)
        self.check_button.setEnabled(enabled)
        self.details_button.setEnabled(enabled)
        self.monitor_box.setEnabled(enabled)

        self.check_button.setText("Проверить соединение")

    def show_profile(self):
        profile_id = self.profile_box.currentData()
        profile = self.config.get_profiles().get(profile_id, {})

        self.profile_description.setPlainText(
            profile.get("description", "")
            + "\n\n"
            + "\n".join(profile.get("parameters", []))
        )

    def select_profile(self):
        if self.operation_busy() or getattr(self, "_closing", False):
            return
        profile_id = self.profile_box.currentData()

        if self.config.select_profile(profile_id):
            profile = self.config.get_active_profile()

            self.active_label.setText("Активный профиль: " + profile["name"])

            self.write_log("Выбран профиль: " + profile["name"])

    def toggle_monitor(self, enabled):
        if enabled and (self.operation_busy() or getattr(self, "_closing", False)):
            previous = self.monitor_box.blockSignals(True)
            self.monitor_box.setChecked(False)
            self.monitor_box.blockSignals(previous)
            return
        if enabled:
            result = self.monitor.start()
            self.write_log("Мониторинг запущен: " + str(result))
        else:
            self.monitor.stop_event.set()
            self.write_log("Запрошена остановка мониторинга")

    def write_log(self, message):
        from datetime import datetime

        timestamp = datetime.now().strftime("%H:%M:%S")

        self.log_view.appendPlainText(f"[{timestamp}] {message}")

    def closeEvent(self, event):
        self._closing = True
        self._pending_action = None
        self.monitor.stop_event.set()

        if not self.engine.lock.acquire(blocking=False):
            self.monitor.stop_event.set()
            self.engine.cancel_analysis()
            event.ignore()
            self.power_button.setEnabled(False)
            self.monitor.stop_event.set()
            QTimer.singleShot(1000, self.close)
            return

        self.engine.lock.release()
        worker = getattr(self, "engine_worker", None)

        if worker is not None and worker.isRunning():
            event.ignore()
            self.power_button.setEnabled(False)
            self.monitor.stop_event.set()
            self.write_log("Дождитесь завершения операции")
            QTimer.singleShot(1000, self.close)
            return

        if self.worker and self.worker.isRunning():
            self.write_log("Дождитесь завершения диагностики")
            event.ignore()
            self.power_button.setEnabled(False)
            self.monitor.stop_event.set()
            QTimer.singleShot(1000, self.close)
            return

        self.monitor.stop_event.set()

        if self.monitor.is_running():
            self.write_log("Завершается мониторинг. Повторите закрытие.")
            event.ignore()
            self.power_button.setEnabled(False)
            self.monitor.stop_event.set()
            QTimer.singleShot(1000, self.close)
            return

        self.timer.stop()

        if not self.engine.stop():
            self._closing = False
            self.timer.start(1000)
            self.power_button.setEnabled(True)
            self.write_log("Shutdown failed: " + str(self.engine.last_error))
            event.ignore()
            return

        cancel_flag = DATA_DIR / "cancel_analysis.flag"

        cancel_flag.unlink(missing_ok=True)

        self.progress_timer.stop()

        if getattr(self, "tray", None):
            self.tray.hide()

        event.accept()


from PySide6.QtWidgets import QFrame, QToolButton, QProgressBar
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtCore import QSize


STYLE = """
QMainWindow, QWidget {
    background: #1b1b1b;
    color: #e7e7e7;
    font-family: Segoe UI;
    font-size: 13px;
}
QPushButton {
    background: #222222;
    border: none;
    border-radius: 8px;
    padding: 12px;
}
QPushButton:hover {
    background: #303030;
}
QPushButton:disabled {
    color: #666666;
}
QToolButton {
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 8px;
    color: #cccccc;
}
QToolButton:hover {
    background: #292929;
}
QToolButton:checked {
    color: #369fff;
}
QComboBox {
    background: #1b1b1b;
    border: none;
    padding: 8px;
}
QComboBox QAbstractItemView {
    background: #292929;
    selection-background-color: #363636;
}
QTableWidget, QPlainTextEdit {
    background: #202020;
    border: 1px solid #383838;
    border-radius: 6px;
    gridline-color: #303030;
}
QHeaderView::section {
    background: #292929;
    color: #cccccc;
    padding: 10px;
    border: none;
}
QTabWidget::pane {
    border: none;
}
"""


ICONS = {
    "shield": '<path d="M12 2 21 6v6c0 5-9 10-9 10S3 17 3 12V6z"/>',
    "home": '<path d="m3 10 9-7 9 7v11h-7v-7h-4v7H3z"/>',
    "activity": '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="m5 14 4-5 4 7 3-5 3 2"/>',
    "profiles": '<path d="M3 5h18M3 12h18M3 19h18M8 2v6M16 9v6M10 16v6"/>',
    "logs": '<path d="M5 3h12v15H5zM8 7h6M8 11h6M8 15h4M8 21h13V6"/>',
    "settings": '<path d="m9 3 1-2h4l1 2 3 2 2 1 1 4-2 2v3l1 2-3 3-2-1h-3l-2 2-4-1-1-2-2-3-2-1v-4l2-1 2-3z" transform="translate(1 1) scale(.9)"/><circle cx="12" cy="12" r="3"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
    "power": '<path d="M12 2v10M6 5a9 9 0 1 0 12 0"/>',
    "refresh": '<path d="M20 7v5h-5M4 17v-5h5M5 8a8 8 0 0 1 14-2l1 6M4 12l1 6a8 8 0 0 0 14-2"/>',
}


def make_icon(name, color="#cccccc"):
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'width="24" height="24" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.7" '
        'stroke-linecap="round" stroke-linejoin="round">' + ICONS[name] + "</svg>"
    )

    pixmap = QPixmap()
    pixmap.loadFromData(svg.encode("utf-8"), "SVG")
    return QIcon(pixmap)


def separator():
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet("background: #383838;")
    return line


from PySide6.QtWidgets import QSystemTrayIcon, QMenu
from PySide6.QtCore import QEvent


class RedesignedWindow(MainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("NetworkAccess")
        self.setMinimumSize(550, 630)
        self.resize(650, 720)

        content = self.takeCentralWidget()

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(0)

        self.setCentralWidget(root)

        # Header
        header = QHBoxLayout()
        header.setContentsMargins(0, 3, 0, 14)

        shield = QLabel()
        shield.setPixmap(make_icon("shield", "#369fff").pixmap(19, 19))
        header.addWidget(shield)

        name = QLabel("NetworkAccess")
        name.setStyleSheet("font-size: 17px; font-weight: 600;")
        header.addWidget(name)
        header.addStretch()

        version = QLabel("v0.6")
        version.setStyleSheet("color: #aaaaaa;")
        header.addWidget(version)

        settings = QToolButton()
        settings.setIcon(make_icon("settings"))
        settings.setIconSize(QSize(17, 17))
        settings.clicked.connect(lambda: self.navigate(4))
        header.addWidget(settings)

        layout.addLayout(header)
        layout.addWidget(separator())

        # Main content
        content.tabBar().hide()
        layout.addWidget(content, 1)

        layout.addWidget(separator())

        # Bottom navigation
        navigation = QHBoxLayout()
        navigation.setContentsMargins(0, 10, 0, 0)
        navigation.setSpacing(4)

        self.navigation_buttons = []

        items = [
            ("Главная", "home"),
            ("Диагностика", "activity"),
            ("Профили", "profiles"),
            ("Журнал", "logs"),
            ("Настройки", "settings"),
        ]

        for index, (text, icon_name) in enumerate(items):
            button = QToolButton()
            button.setText(text)
            button.setIcon(make_icon(icon_name))
            button.setIconSize(QSize(19, 19))
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setCheckable(True)
            button.setMinimumHeight(52)

            button.clicked.connect(lambda checked=False, i=index: self.navigate(i))

            navigation.addWidget(button, 1)
            self.navigation_buttons.append((button, icon_name))

        layout.addLayout(navigation)

        self.home_profile.currentIndexChanged.connect(self.change_home_profile)

        self.navigate(0)

        self.progress_timer = QTimer(self)
        self.progress_timer.timeout.connect(self.update_startup_progress)
        self.progress_timer.start(150)
        self.setup_tray()

    def build_home(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        layout.addStretch(1)

        # Compact power indicator
        self.power_button = QPushButton()
        self.power_button.setFixedSize(94, 94)
        self.power_button.setIconSize(QSize(49, 49))
        self.power_button.clicked.connect(self.toggle_engine)

        layout.addWidget(self.power_button, alignment=Qt.AlignCenter)

        self.status_label = QLabel("Отключено")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("font-size: 20px; font-weight: 600;")
        layout.addWidget(self.status_label)

        self.uptime_label = QLabel("Сетевое ядро остановлено")
        self.uptime_label.setAlignment(Qt.AlignCenter)
        self.uptime_label.setStyleSheet("color: #bbbbbb; font-size: 13px;")
        layout.addWidget(self.uptime_label)

        self.mode_label = QLabel("")
        self.mode_label.setAlignment(Qt.AlignCenter)
        self.mode_label.setStyleSheet("color: #d6a64c; font-size: 11px;")
        layout.addWidget(self.mode_label)
        self.mode_label.hide()

        self.startup_bar = QProgressBar()
        self.startup_bar.setFixedSize(210, 6)
        self.startup_bar.setTextVisible(False)
        self.startup_bar.setRange(0, 0)
        self.startup_bar.setStyleSheet(
            "QProgressBar {"
            "background: #303438;"
            "border: none;"
            "border-radius: 3px;"
            "}"
            "QProgressBar::chunk {"
            "border-radius: 3px;"
            "background: qlineargradient("
            "x1:0, y1:0, x2:1, y2:0,"
            "stop:0 #1677ff, stop:1 #31e5dc);"
            "}"
        )

        layout.addWidget(self.startup_bar, alignment=Qt.AlignCenter)

        self.startup_caption = QLabel("")
        self.startup_caption.setAlignment(Qt.AlignCenter)
        self.startup_caption.setWordWrap(True)
        self.startup_caption.setStyleSheet("color: #929da8; font-size: 11px;")
        layout.addWidget(self.startup_caption)

        self.startup_bar.hide()
        self.startup_caption.hide()

        layout.addStretch(1)
        layout.addWidget(separator())

        # Configuration selector
        profile_row = QHBoxLayout()
        profile_row.setContentsMargins(0, 10, 0, 10)

        profile_label = QLabel("Конфигурация")
        profile_label.setStyleSheet("color: #bbbbbb;")

        profile_row.addWidget(profile_label)
        profile_row.addStretch()

        self.home_profile = QComboBox()

        for profile_id, profile in self.config.get_working_profiles().items():
            if profile.get("enabled"):
                title = "Тестовая" if profile_id == "test" else profile["name"]
                self.home_profile.addItem(title, profile_id)

        active = self.config.get_active_profile()["id"]
        self.home_profile.setCurrentIndex(self.home_profile.findData(active))

        profile_row.addWidget(self.home_profile)
        layout.addLayout(profile_row)

        self.active_label = QLabel()
        self.active_label.hide()

        layout.addWidget(separator())

        # Resource availability
        resource_header = QHBoxLayout()
        resource_header.setContentsMargins(0, 12, 0, 4)

        heading = QLabel("Доступность ресурсов")
        heading.setStyleSheet("font-size: 14px; font-weight: 600;")
        resource_header.addWidget(heading)
        resource_header.addStretch()

        self.check_button = QToolButton()
        self.check_button.setIcon(make_icon("refresh"))
        self.check_button.setIconSize(QSize(17, 17))
        self.check_button.setToolTip("Проверить соединение")
        self.check_button.clicked.connect(self.start_diagnostics)

        resource_header.addWidget(self.check_button)
        layout.addLayout(resource_header)

        resources = [
            ("google.com", "Google"),
            ("youtube.com", "YouTube"),
            ("discord.com", "Discord"),
            ("ya.ru", "Яндекс"),
        ]

        self.hosts = [host for host, _ in resources]
        self.resource_labels = {}
        self.resource_profiles = {}
        self.resource_latency = {}

        for host, name in resources:
            row = QHBoxLayout()
            row.setContentsMargins(0, 3, 0, 3)

            icon = QLabel()
            icon.setPixmap(make_icon("globe").pixmap(15, 15))
            row.addWidget(icon)
            name_label = QLabel(name)
            name_label.setMinimumWidth(75)
            row.addWidget(name_label)
            row.addStretch()

            profile_label = QLabel("—")
            profile_label.setAlignment(Qt.AlignCenter)
            profile_label.setStyleSheet("color: #999999; font-size: 11px;")
            row.addWidget(profile_label, 1)

            latency_label = QLabel("—")
            latency_label.setFixedWidth(85)
            latency_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            latency_label.setStyleSheet("color: #888888;")
            row.addWidget(latency_label)

            self.resource_profiles[host] = profile_label
            self.resource_latency[host] = latency_label

            status = QLabel("Не проверено")
            status.setFixedWidth(105)
            status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            status.setStyleSheet("color: #888888;")

            self.resource_labels[host] = status

            row.addWidget(status)
            layout.addLayout(row)

        # Compatibility with existing diagnostics
        self.home_table = QTableWidget(5, 2, page)
        self.home_table.hide()

        layout.addSpacing(15)

        self.tabs.addTab(page, "Главная")

    def navigate(self, index):
        self.tabs.setCurrentIndex(index)

        for i, (button, icon_name) in enumerate(self.navigation_buttons):
            active = i == index
            button.setChecked(active)
            button.setIcon(make_icon(icon_name, "#369fff" if active else "#cccccc"))

    def refresh_status(self):
        if self.operation_busy():
            return
        if not self.engine.lock.acquire(blocking=False):
            return

        try:
            status = self.engine.get_status()
        finally:
            self.engine.lock.release()

        running = status["running"]

        current_session = (status["pid"], status["profile"] if running else None)

        previous_session = getattr(self, "_display_session", None)

        if current_session != previous_session:
            self._display_session = current_session
            self.reset_resource_status()

            with self.monitor.lock:
                self.last_cycle = self.monitor.cycles

        if not running and status.get("last_error"):
            self.status_label.setText("Ошибка")
            self.uptime_label.setText("Подробности в журнале")
            self.power_button.setIcon(make_icon("power", "#ef4444"))
            self.power_button.setStyleSheet(
                "QPushButton {"
                "background: #352323;"
                "border: 2px solid #ef4444;"
                "border-radius: 47px;"
                "}"
                "QPushButton:hover {"
                "background: #452828;"
                "}"
                "QPushButton:pressed {"
                "background: #211717;"
                "padding-top: 4px;"
                "}"
            )

            error = status["last_error"]

            if getattr(self, "_shown_engine_error", None) != error:
                self._shown_engine_error = error
                self.write_log(error)

            return

        self._shown_engine_error = None

        if running:
            self.status_label.setText("Подключено")
            seconds = int(status["uptime"])
            hours, remainder = divmod(seconds, 3600)
            minutes, seconds = divmod(remainder, 60)

            self.uptime_label.setText(
                f"Время работы: {hours:02d}:{minutes:02d}:{seconds:02d}"
            )

            self.power_button.setIcon(make_icon("power", "#4ade80"))
            self.power_button.setStyleSheet(
                "QPushButton { background: #202b25;"
                "border: 2px solid #22c55e;"
                "border-radius: 47px;"
                "}"
                "QPushButton:hover {"
                "border-color: #94a3b8;"
                "}"
                "QPushButton:pressed {"
                "background: #151719;"
                "border: 3px solid #64748b;"
                "padding-top: 4px; }"
            )
        else:
            self.status_label.setText("Отключено")
            self.uptime_label.setText("Сетевое ядро остановлено")

            self.power_button.setIcon(make_icon("power", "#94a3b8"))
            self.power_button.setStyleSheet(
                "QPushButton { background: #242628;"
                "border: 2px solid #64748b;"
                "border-radius: 47px;"
                "}"
                "QPushButton:hover {"
                "border-color: #94a3b8;"
                "}"
                "QPushButton:pressed {"
                "background: #151719;"
                "border: 3px solid #64748b;"
                "padding-top: 4px; }"
            )

        with self.monitor.lock:
            cycles = self.monitor.cycles
            results = list(self.monitor.last_results)

        if cycles != self.last_cycle:
            self.last_cycle = cycles
            self.display_results(results)

    def display_results(self, results):
        super().display_results(results)

        labels = {
            "AVAILABLE": ("Доступен", "#22c55e"),
            "UNAVAILABLE": ("Недоступен", "#ff6060"),
            "REDIRECT": ("Перенаправление", "#22c55e"),
            "DNS_FAILURE": ("Ошибка DNS", "#ff6060"),
            "TCP_FAILURE": ("Ошибка TCP", "#ff6060"),
            "TLS_FAILURE": ("Ошибка TLS", "#ff6060"),
            "HTTP_FAILURE": ("Ошибка HTTP", "#ff6060"),
            "ACCESS_DENIED": ("HTTP 403", "#f97316"),
            "RATE_LIMIT": ("HTTP 429", "#f97316"),
            "SERVER_ERROR": ("Ошибка сервера", "#ff6060"),
            "HTTP_ERROR": ("Ошибка HTTP", "#ff6060"),
        }

        for result in results:
            domain = result["domain"]
            classification = self.analyzer.analyze(result)

            text, color = labels.get(classification, (classification, "#aaaaaa"))

            if domain in self.resource_labels:
                label = self.resource_labels[domain]
                label.setText(text)
                label.setStyleSheet(f"color: {color};")

                profile = self.resource_profiles[domain]
                latency = self.resource_latency[domain]

                available = classification == "AVAILABLE"
                active = self.engine.running_profile

                if available and active and domain in ("youtube.com", "discord.com"):
                    profile.setText(active)
                else:
                    profile.setText("—")

                http_stage = result.get("stages", {})

                if isinstance(http_stage, dict):
                    http_stage = http_stage.get("HTTP") or http_stage.get("http") or {}
                elif isinstance(http_stage, list):
                    http_stage = next(
                        (
                            stage
                            for stage in http_stage
                            if isinstance(stage, dict)
                            and str(stage.get("name", stage.get("stage", ""))).upper()
                            == "HTTP"
                        ),
                        {},
                    )
                else:
                    http_stage = {}

                ms = (
                    http_stage.get("latency_ms")
                    if isinstance(http_stage, dict)
                    else None
                )

                if available and isinstance(ms, (int, float)):
                    latency.setText(f"{ms:.0f} мс")

                    speed_color = (
                        "#4ade80"
                        if ms <= 500
                        else "#fbbf24"
                        if ms <= 1000
                        else "#ff6060"
                    )

                    latency.setStyleSheet(f"color: {speed_color};")
                else:
                    latency.setText("—")
                    latency.setStyleSheet("color: #888888;")

    def start_diagnostics(self):
        if self.operation_busy() or getattr(self, "_closing", False):
            return
        if self.monitor.is_running():
            return

        if self.worker and self.worker.isRunning():
            return

        super().start_diagnostics()

        self.check_button.setText("Проверка соединения...")
        self.check_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)

        self.details_button.setText("Выполняется диагностика...")

        self.loading_angle = 0

        if not hasattr(self, "loading_timer"):
            self.loading_timer = QTimer(self)
            self.loading_timer.timeout.connect(self.animate_loading)

        self.loading_timer.start(70)

    def animate_loading(self):
        from PySide6.QtGui import QTransform

        self.loading_angle = (self.loading_angle + 30) % 360

        pixmap = make_icon("refresh", "#369fff").pixmap(24, 24)

        rotated = pixmap.transformed(
            QTransform().rotate(self.loading_angle), Qt.SmoothTransformation
        )

        self.check_button.setIcon(QIcon(rotated))

    def diagnostics_finished(self):
        super().diagnostics_finished()

        if hasattr(self, "loading_timer"):
            self.loading_timer.stop()

        self.check_button.setText("")
        self.check_button.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.check_button.setIcon(make_icon("refresh"))

        self.details_button.setText("Запустить диагностику")

    def refresh_profile_lists(self):
        profiles = self.config.get_profiles()
        working = self.config.get_working_profiles()
        active = self.config.get_active_profile()["id"]

        for box, items in ((self.profile_box, profiles), (self.home_profile, working)):
            previous = box.blockSignals(True)

            try:
                box.clear()

                for profile_id, profile in items.items():
                    if profile.get("enabled"):
                        box.addItem(profile["name"], profile_id)

                index = box.findData(active)

                if index >= 0:
                    box.setCurrentIndex(index)
                else:
                    box.setCurrentIndex(-1)

            finally:
                box.blockSignals(previous)

        self.show_profile()

    def reset_resource_status(self):
        for host in self.hosts:
            self.resource_labels[host].setText("Не проверено")
            self.resource_labels[host].setStyleSheet("color: #888888;")

            self.resource_profiles[host].setText("—")

            self.resource_latency[host].setText("—")
            self.resource_latency[host].setStyleSheet("color: #888888;")

        self.details_table.setRowCount(0)

    def change_home_profile(self):
        if self.operation_busy() or getattr(self, "_closing", False):
            return
        profile_id = self.home_profile.currentData()
        index = self.profile_box.findData(profile_id)

        if index >= 0:
            self.profile_box.setCurrentIndex(index)
            self.select_profile()

    def select_profile(self):
        if self.operation_busy() or getattr(self, "_closing", False):
            return
        super().select_profile()

        active = self.config.get_active_profile()["id"]
        index = self.home_profile.findData(active)

        if index >= 0:
            self.home_profile.blockSignals(True)
            self.home_profile.setCurrentIndex(index)
            self.home_profile.blockSignals(False)

    def setup_tray(self):
        self.tray = None

        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(QApplication.instance().windowIcon())
        self.tray.setToolTip("NetworkAccess")

        menu = QMenu(self)

        menu.addAction("Открыть NetworkAccess", self.restore_from_tray)

        menu.addSeparator()

        menu.addAction("Выход", self.close)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.show()

    def restore_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.restore_from_tray()

    def changeEvent(self, event):
        super().changeEvent(event)

        if event.type() == QEvent.Type.WindowStateChange:
            if self.isMinimized() and getattr(self, "tray", None):
                QTimer.singleShot(0, self.hide)

    def update_startup_progress(self):
        import json

        busy = self.operation_busy()
        was_busy = getattr(self, "_operation_was_busy", False)
        self._operation_was_busy = busy

        if busy != was_busy:
            self.set_operation_controls(busy)

        if not busy:
            self.startup_bar.hide()
            self.startup_caption.hide()

            if was_busy and not getattr(self, "_closing", False):
                self.refresh_profile_lists()

            return

        self.startup_bar.show()
        self.startup_caption.show()

        path = DATA_DIR / "analysis_progress.json"

        try:
            progress = json.loads(path.read_text(encoding="utf-8"))

            total = progress["total"]
            done = progress["done"]
            name = progress["profile"]

            self.startup_bar.setRange(0, total)
            self.startup_bar.setValue(done)

            if done < total:
                self.status_label.setText("Подбор конфигураций...")
                self.startup_caption.setText(
                    f"Проверка {done + 1}/{total} · {name}\nДождитесь окончания подбора."
                )
            else:
                self.startup_caption.setText("Выбор рабочей конфигурации...")

        except (OSError, ValueError, KeyError):
            self.startup_bar.setRange(0, 0)
            self.startup_caption.setText("Выполняется сетевая операция...")


if __name__ == "__main__":
    from single_instance import SingleInstance
    from PySide6.QtWidgets import QMessageBox

    instance = SingleInstance()

    try:
        import ctypes
        from app_paths import ASSETS_DIR

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "NetworkAccess.Application"
        )

        app = QApplication(sys.argv)
        app.setWindowIcon(QIcon(str(ASSETS_DIR / "networkaccess.ico")))
        app.setApplicationName("NetworkAccess")
        app.setStyleSheet(STYLE)

        if not instance.acquired:
            QMessageBox.information(None, "NetworkAccess", "Программа уже запущена.")
            sys.exit(0)

        from windows_job import protect_process_tree

        process_tree_job = protect_process_tree()

        from database import Database
        from database_bootstrap import initialize_profile_database

        Database().initialize()
        initialize_profile_database()

        window = RedesignedWindow()
        window.setWindowIcon(app.windowIcon())
        window.show()

        sys.exit(app.exec())

    finally:
        instance.close()
