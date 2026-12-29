"""The offline suite must never contact a broker, Telegram or any other service."""
import socket
import pytest


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError('Offline test attempted a network connection.')
    monkeypatch.setattr(socket.socket, 'connect', denied)
    monkeypatch.setattr('requests.sessions.Session.request', denied)
