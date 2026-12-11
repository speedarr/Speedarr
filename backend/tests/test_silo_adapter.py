"""Silo's native v2 session contract and Speedarr connection-test wiring."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import pytest

from app.api.settings import TestConnectionRequest as ConnectionRequest
from app.api.settings import test_connection as run_connection_test
from app.clients.media_server_factory import create_media_server
from app.clients.silo import SiloServer
from app.config import MediaServerConfig, REDACTED


@pytest.fixture
def silo():
    client = create_media_server(MediaServerConfig(
        id="silo-1", name="My Silo", type="silo", url="http://silo:8090/", api_key="sa_test",
    ))
    assert isinstance(client, SiloServer)
    client._session = MagicMock(closed=False)
    return client


def response(items=(), *, cursor=None):
    page = {"has_more": cursor is not None}
    if cursor is not None:
        page["next_cursor"] = cursor
    resp = MagicMock(status=200, json=AsyncMock(return_value={"items": list(items), "page": page}))
    context = MagicMock()
    context.__aenter__.return_value = resp
    return context


@pytest.mark.asyncio
async def test_active_streams_follow_cursor_and_normalize_silo_sessions(silo):
    silo.session.get.side_effect = [
        response([{
            "session_id": "a", "username": "alice", "user_id": "7", "media_type": "episode",
            "media_title": "Pilot", "series_title": "Test Series", "season_number": 1,
            "episode_number": 2, "stream_location": "remote", "client_ip": "192.168.1.9",
            "stream_bitrate_kbps": 2500, "target_bitrate_kbps": 4000, "source_bitrate_kbps": 9000,
            "is_paused": True, "effective_play_method": "transcode", "file_duration": 1800,
            "position_seconds": 74.5,
        }], cursor="next-page"),
        response([{
            "session_id": "b", "stream_location": "local", "client_ip": "8.8.8.8",
            "stream_bitrate_kbps": None, "source_bitrate_kbps": 14000, "play_method": "direct",
        }]),
    ]

    remote, local = await silo.get_active_streams()

    assert remote["session_id"] == "silo-1:a"
    assert remote["server_type"] == "silo"
    assert remote["server_name"] == "My Silo"
    assert remote["state"] == "paused"
    assert remote["is_lan"] is False
    assert remote["stream_bitrate_mbps"] == 2.5
    assert remote["stream_bandwidth_mbps"] == 0
    assert remote["transcode_decision"] == "transcode"
    assert remote["grandparent_title"] == "Test Series"
    assert remote["progress_seconds"] == 74.5
    assert local["is_lan"] is True
    assert local["stream_bitrate_mbps"] == 14
    assert local["transcode_decision"] == "direct play"
    first, second = silo.session.get.call_args_list
    assert first.args == ("http://silo:8090/api/v2/admin/sessions",)
    assert first.kwargs == {
        "params": {"limit": 100}, "headers": {"Authorization": "Bearer sa_test"},
        "allow_redirects": False,
    }
    assert second.kwargs["params"] == {"limit": 100, "cursor": "next-page"}


def test_manual_lan_override_takes_priority_over_silo_location(silo):
    silo.lan_networks = ["10.0.0.0/8"]
    stream = silo._normalize_session({
        "session_id": "a", "client_ip": "10.1.2.3", "stream_location": "remote",
        "target_bitrate_kbps": 4000, "source_bitrate_kbps": 9000,
    })
    assert stream["is_lan"] is True
    assert stream["stream_bitrate_mbps"] == 4


@pytest.mark.asyncio
async def test_idle_server_is_connected(silo):
    silo.session.get.return_value = response()
    assert await silo.test_connection() is True
    assert silo.session.get.call_args.kwargs["params"] == {"limit": 1}
    assert await silo.get_active_streams() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403, 503])
async def test_http_error_is_not_an_empty_stream_list(silo, status):
    resp = response()
    resp.__aenter__.return_value.raise_for_status.side_effect = aiohttp.ClientResponseError(
        None, (), status=status,
    )
    silo.session.get.return_value = resp
    assert await silo.test_connection() is False
    with pytest.raises(aiohttp.ClientResponseError):
        await silo.get_active_streams()


@pytest.mark.asyncio
async def test_repeated_cursor_fails_instead_of_returning_partial_data(silo):
    silo.session.get.return_value = response(cursor="repeated")
    with pytest.raises(ValueError, match="cursor"):
        await silo.get_active_streams()


@pytest.mark.asyncio
@pytest.mark.parametrize("url,success", [("http://silo:8090", True), ("http://other:8090", False)])
async def test_settings_connection_test_pins_saved_silo_key(url, success, monkeypatch):
    saved = MediaServerConfig(id="silo-1", type="silo", url="http://silo:8090", api_key="sa_saved")
    state = SimpleNamespace(config=SimpleNamespace(get_all_media_servers=lambda: [saved]))
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    connect = AsyncMock(return_value=True)
    close = AsyncMock()
    monkeypatch.setattr(SiloServer, "test_connection", connect)
    monkeypatch.setattr(SiloServer, "close", close)

    result = await run_connection_test("silo", ConnectionRequest(config={
        "id": saved.id, "url": url, "api_key": REDACTED,
    }), request)

    assert result.success is success
    assert connect.await_count == close.await_count == int(success)