"""Desktop launcher styled to match the ConstructionMCP setup window."""

import sys

from PySide6.QtCore import QProcess, QTimer, Qt
from PySide6.QtGui import QColor, QCloseEvent, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QTabBar,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .desktop_fonts import desktop_fonts
from .registration import CLIENTS, config_text

STYLE = """
QWidget#launcher { background: #f0f0f0; color: #202020; }
QLabel { color: #202020; }
QLabel#hint, QLabel#connectionStatus { color: #444; }
QFrame#masthead, QFrame#footer, QFrame#toolbar { background: #e7e7e7; }
QFrame#masthead, QFrame#toolbar { border-bottom: 1px solid #aaa; }
QFrame#footer { border-top: 1px solid #aaa; }
QFrame#configPanel { background: #fff; border: 1px solid #aaa; }
QLabel#mark { color: #245e92; background: #f4f8fc; border: 1px solid #738da4; }
QPlainTextEdit {
    background: #fff; color: #202020; border: 0; padding: 7px 9px;
    selection-background-color: #245e92; selection-color: #fff;
}
QTextBrowser { background: #f0f0f0; color: #202020; border: 0; padding: 10px; }
QPushButton, QTabBar::tab {
    color: #202020; border: 1px solid #969696; border-radius: 3px; padding: 4px 10px;
    background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 #fff, stop: 1 #e5e5e5);
}
QPushButton:hover, QTabBar::tab:hover { background: #dbe9f8; border-color: #7297bb; }
QPushButton:pressed { background: #d0dfed; }
QPushButton:checked { background: #dbe9f8; border-color: #7297bb; }
QPushButton:disabled { color: #555; background: #e7e7e7; }
QTabBar::tab {
    border-bottom-left-radius: 0; border-bottom-right-radius: 0; margin-right: 3px;
}
QTabBar::tab:selected { color: #173e64; background: #fff; border-bottom-color: #fff; }
QPushButton:focus, QTabBar::tab:focus, QPlainTextEdit:focus, QTextBrowser:focus {
    border-color: #245e92;
}
QFrame#connectionIndicator { border: 1px solid #505050; border-radius: 4px; }
"""

HELP = """
<h2>Connect your client</h2>
<p>Select a client in <b>Connect</b> and copy its configuration. Add it to the client's
MCP settings and reload the client. The client starts <code>design-mcp</code>
when it connects, so you can close this window.</p>
<h2>Run a design calculation</h2>
<ol>
<li>Ask your client for a <code>get_design_example</code> request for a calculator
such as <code>lumen_method</code>.</li>
<li>Run that calculator with the request and review its status and checks.</li>
<li>Ask for <code>render_design_report</code> to get a standalone HTML report.</li>
</ol>
<h2>Check the connection</h2>
<p><b>Test connection</b> starts a temporary local server and reads the MCP tool
catalog. If the test succeeds but your client cannot connect, check that it
uses the same command and arguments as the configuration shown here.</p>
"""


class Launcher(QWidget):
    """Display client registration and test the corresponding server command."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("launcher")
        self.setWindowTitle("Design MCP")
        self.setMinimumSize(500, 610)
        self.resize(790, 690)
        ui_font, self.code_font = desktop_fonts()
        self.setFont(ui_font)
        self.setStyleSheet(STYLE)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._connect_page())
        self.help_page = QTextBrowser()
        self.help_page.document().setDefaultFont(ui_font)
        self.help_page.setHtml(HELP)
        self.pages.addWidget(self.help_page)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._masthead())
        layout.addWidget(self.pages, 1)

        self.process = QProcess(self)
        self.process.errorOccurred.connect(self._process_error)
        self.process.finished.connect(self._process_finished)
        self.copy_reset = QTimer(self)
        self.copy_reset.setInterval(2000)
        self.copy_reset.setSingleShot(True)
        self.copy_reset.timeout.connect(lambda: self.copy_button.setText("Copy config"))
        self.client.currentChanged.connect(self._select_client)
        self.copy_button.clicked.connect(self._copy_config)
        self.test_button.clicked.connect(self._check_connection)
        self._select_client()

    def _masthead(self) -> QFrame:
        masthead = QFrame()
        masthead.setObjectName("masthead")
        header = QHBoxLayout(masthead)
        header.setContentsMargins(14, 8, 14, 8)
        header.setSpacing(9)
        mark = self._label("", "mark")
        mark.setFixedSize(24, 24)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        grid = QPixmap(14, 14)
        grid.fill(Qt.GlobalColor.transparent)
        with QPainter(grid) as painter:
            painter.setPen(QColor("#245e92"))
            painter.drawRect(0, 0, 13, 13)
            painter.drawLine(7, 0, 7, 13)
            painter.drawLine(0, 7, 13, 7)
        mark.setPixmap(grid)
        header.addWidget(mark)
        header.addWidget(self._heading("Design MCP", 1.05))
        header.addStretch(1)

        views = QButtonGroup(self)
        self.connect_button = QPushButton("Connect")
        self.help_button = QPushButton("Help")
        for index, button in enumerate((self.connect_button, self.help_button)):
            button.setCheckable(True)
            views.addButton(button, index)
            header.addWidget(button)
        self.connect_button.setChecked(True)
        views.idClicked.connect(self.pages.setCurrentIndex)
        return masthead

    def _connect_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        content = QVBoxLayout()
        content.setContentsMargins(20, 18, 20, 20)
        content.setSpacing(8)
        content.addWidget(self._heading("Connect your agent", 1.32))
        intro = self._label("Copy the configuration into your client’s MCP settings.", "intro")
        intro.setWordWrap(True)
        content.addWidget(intro)
        lifecycle = self._label(
            "You can close this launcher after setup. Your AI client starts the server when it connects.", "hint"
        )
        lifecycle.setWordWrap(True)
        content.addWidget(lifecycle)
        content.addSpacing(8)
        content.addWidget(self._configuration_panel())
        self.hint = self._label("", "hint")
        self.hint.setWordWrap(True)
        content.addWidget(self.hint)
        layout.addLayout(content)
        layout.addStretch(1)
        layout.addWidget(self._connection_footer())
        return page

    def _configuration_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("configPanel")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(1, 1, 1, 1)
        panel_layout.setSpacing(0)
        toolbar = QFrame()
        toolbar.setObjectName("toolbar")
        controls = QHBoxLayout(toolbar)
        controls.setContentsMargins(6, 5, 6, 0)
        self.client = QTabBar()
        self.client.setAccessibleName("MCP client")
        self.client.setExpanding(False)
        for key, (title, _) in CLIENTS.items():
            self.client.setTabData(self.client.addTab(title), key)
        controls.addWidget(self.client, 0, Qt.AlignmentFlag.AlignBottom)
        controls.addStretch(1)
        self.copy_button = QPushButton("Copy config")
        copy_area = QVBoxLayout()
        copy_area.setContentsMargins(0, 0, 0, 5)
        copy_area.addWidget(self.copy_button)
        controls.addLayout(copy_area)
        panel_layout.addWidget(toolbar)

        self.preview = QPlainTextEdit()
        self.preview.setAccessibleName("Client configuration snippet")
        self.preview.setReadOnly(True)
        self.preview.setFont(self.code_font)
        self.preview.setFixedHeight(200)
        panel_layout.addWidget(self.preview)
        return panel

    def _connection_footer(self) -> QFrame:
        footer = QFrame()
        footer.setObjectName("footer")
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(7)
        self.indicator = QFrame()
        self.indicator.setObjectName("connectionIndicator")
        self.indicator.setFixedSize(8, 8)
        self.indicator.setStyleSheet("background: #888;")
        layout.addWidget(self.indicator)
        self.status = self._label("Connection unchecked", "connectionStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status, 1)
        self.test_button = QPushButton("Test connection")
        layout.addWidget(self.test_button)
        return footer

    @staticmethod
    def _label(text: str, name: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    def _heading(self, text: str, scale: float) -> QLabel:
        label = self._label(text, "heading")
        font = QFont(self.font())
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * scale)
        else:
            font.setPixelSize(round(font.pixelSize() * scale))
        font.setBold(True)
        label.setFont(font)
        return label

    def _select_client(self) -> None:
        name = self.client.tabData(self.client.currentIndex())
        self.preview.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if name == "generic" else QPlainTextEdit.LineWrapMode.NoWrap
        )
        self.preview.setPlainText(config_text(name))
        self.hint.setText(CLIENTS[name][1])
        self.copy_reset.stop()
        self.copy_button.setText("Copy config")

    def _copy_config(self) -> None:
        QApplication.clipboard().setText(self.preview.toPlainText())
        self.copy_button.setText("Copied")
        self.copy_reset.start()

    def _check_connection(self) -> None:
        self.test_button.setEnabled(False)
        self.status.setText("Connecting to the local server…")
        self.indicator.setStyleSheet("background: #888;")
        self.process.start(sys.executable, ["-P", "-X", "utf8", "-m", "design_suite.mcp", "check"])

    def _process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._set_connection_status(f"Could not start Python. {self.process.errorString()}", False)

    def _process_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        output = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        errors = bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace").strip()
        connected = exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit
        message = output if connected else (
            errors.splitlines()[-1] if errors else "Connection failed. Run design-mcp check for details."
        )
        self._set_connection_status(message, connected)

    def _set_connection_status(self, message: str, connected: bool) -> None:
        self.status.setText(message)
        self.status.setToolTip(message)
        self.indicator.setStyleSheet("background: #2d7c40;" if connected else "background: #ab382c;")
        self.test_button.setEnabled(True)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(800)
        super().closeEvent(event)


def open_launcher() -> int:
    """Open the desktop launcher and run its Qt event loop."""
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Design MCP")
    window = Launcher()
    window.show()
    return app.exec()
