"""Tests for log directory resolution."""

import pytest

from bist_radar.core import paths


def test_windows_log_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "sys", __import__("sys"), raising=False)
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("BIST_RADAR_LOG_DIR", raising=False)

    assert paths.get_log_directory() == tmp_path / "BistRadarAI" / "logs"


def test_linux_log_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "sys", __import__("sys"), raising=False)
    monkeypatch.setattr(paths.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.delenv("BIST_RADAR_LOG_DIR", raising=False)

    assert paths.get_log_directory() == tmp_path / "BistRadarAI" / "logs"


def test_custom_log_directory(monkeypatch, tmp_path):
    custom = tmp_path / "custom-logs"
    monkeypatch.setenv("BIST_RADAR_LOG_DIR", str(custom))

    assert paths.get_log_directory() == custom
    assert not custom.exists()
