# -*- coding: utf-8 -*-
"""
Tests for Server.close_all, Server.restart and Server.shutdown in app/server.py.

A failure while closing the database or the webserver must never prevent Bazarr from restarting or stopping. The
module is imported with create_web_server mocked so no TCP port is bound, and the exit functions are mocked so the
test process keeps running.
"""
import importlib
import sys
from unittest import mock

import pytest
from sqlalchemy.exc import IllegalStateChangeError


@pytest.fixture
def server_module():
    """Import app.server without binding a port and return the module."""
    if "app.server" in sys.modules:
        return sys.modules["app.server"]
    with mock.patch("app.wsgi_server.create_web_server", return_value=mock.Mock()):
        return importlib.import_module("app.server")


@pytest.fixture
def server(server_module, monkeypatch):
    """Return a Server instance with a mock webserver and mocked database close and exit functions."""
    instance = server_module.Server.__new__(server_module.Server)
    instance.server = mock.Mock()
    mocks = mock.Mock()
    monkeypatch.setattr(server_module, "close_database", mocks.close_database)
    monkeypatch.setattr(server_module, "restart_bazarr", mocks.restart_bazarr)
    monkeypatch.setattr(server_module, "stop_bazarr", mocks.stop_bazarr)
    instance.mocks = mocks
    return instance


def test_restart_still_restarts_when_database_close_raises(server):
    server.mocks.close_database.side_effect = IllegalStateChangeError("close() can't be called here")

    server.restart()

    server.server.close.assert_called_once()
    server.mocks.restart_bazarr.assert_called_once_with()


def test_shutdown_still_stops_when_database_close_raises(server):
    server.mocks.close_database.side_effect = IllegalStateChangeError("close() can't be called here")

    server.shutdown(3)

    server.server.close.assert_called_once()
    server.mocks.stop_bazarr.assert_called_once_with(3)


def test_restart_still_restarts_when_webserver_close_raises(server):
    server.server.close.side_effect = OSError(9, "Bad file descriptor")

    server.restart()

    server.mocks.close_database.assert_called_once_with()
    server.mocks.restart_bazarr.assert_called_once_with()


def test_restart_closes_everything_before_restarting(server):
    server.restart()

    assert [name for name, _, _ in server.mocks.mock_calls] == ["close_database", "restart_bazarr"]
    server.server.close.assert_called_once()
