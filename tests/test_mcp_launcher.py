"""Verify the desktop registration and the live connection control."""

import os

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("mcp")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from design_suite.mcp.gui import Launcher
from design_suite.mcp.registration import CLIENTS, config_text


def test_launcher_copies_each_configuration_and_checks_connection(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    app = QApplication.instance() or QApplication([])
    launcher = Launcher()
    launcher.show()
    try:
        for index, key in enumerate(CLIENTS):
            QTest.mouseClick(
                launcher.client, Qt.MouseButton.LeftButton,
                pos=launcher.client.tabRect(index).center(),
            )
            assert launcher.preview.toPlainText() == config_text(key)
            QTest.mouseClick(launcher.copy_button, Qt.MouseButton.LeftButton)
            assert app.clipboard().text() == config_text(key)
            assert launcher.copy_button.text() == "Copied"

        QTest.mouseClick(launcher.help_button, Qt.MouseButton.LeftButton)
        assert launcher.pages.currentWidget() is launcher.help_page
        assert "render_design_report" in launcher.help_page.workflow.toPlainText()
        launcher.help_page.setCurrentIndex(1)
        launcher.help_page.search.setText("roughness_method")
        assert launcher.help_page.tools.currentItem().text() == "gravity_pipe"
        assert "Choices camp, constant" in launcher.help_page.details.toPlainText()
        launcher.help_page.search.setText("outlet_minus_inlet_velocity_head")
        assert launcher.help_page.tools.currentItem().text() == "pump_head"
        assert "Units m, ft" in launcher.help_page.details.toPlainText()
        QTest.mouseClick(launcher.connect_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(launcher.test_button, Qt.MouseButton.LeftButton)
        assert not launcher.test_button.isEnabled()
        for _ in range(250):
            if launcher.test_button.isEnabled():
                break
            QTest.qWait(40)
        assert launcher.test_button.isEnabled()
        assert launcher.status.text() == "Connected · 10 MCP tools"
    finally:
        launcher.close()
