"""Silo media server adapter using its native read-only monitoring API."""
import asyncio
from typing import Any, Dict, List

import aiohttp
from loguru import logger

from app.clients.base_media_server import BaseMediaServer
from app.config import MediaServerConfig
from app.utils.network import classify_lan, is_private_ip


class SiloServer(BaseMediaServer):
    type = "silo"

    def __init__(self, cfg: MediaServerConfig):
        super().__init__(cfg)
        self.api_key = cfg.api_key

    @property
    def session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=2))
        return self._session

    async def _read_page(self, params: Dict[str, Any]) -> Dict[str, Any]:
        async with self.session.get(
            f"{self.url}/api/v2/admin/sessions",
            params=params,
            headers={"Authorization": f"Bearer {self.api_key}"},
            allow_redirects=False,
        ) as resp:
            resp.raise_for_status()
            if resp.status != 200:
                raise ValueError(f"Unexpected Silo sessions status: {resp.status}")
            data = await resp.json()
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("items"), list)
            or not isinstance(data.get("page"), dict)
            or not isinstance(data["page"].get("has_more"), bool)
        ):
            raise ValueError("Invalid Silo sessions response")
        return data

    async def test_connection(self) -> bool:
        """Verify access to the same endpoint used by polling, even when idle."""
        try:
            await self._read_page({"limit": 1})
            return True
        except Exception as exc:
            logger.warning(f"Silo connection test failed: {type(exc).__name__}")
            return False

    async def get_active_streams(self) -> List[Dict[str, Any]]:
        streams: Dict[str, Dict[str, Any]] = {}
        cursors = set()
        params: Dict[str, Any] = {"limit": 100}
        # Bound the entire poll, not just each individual page.
        async with asyncio.timeout(5):
            while True:
                data = await self._read_page(params)
                for raw in data["items"]:
                    stream = self._normalize_session(raw)
                    streams[stream["session_id"]] = stream
                page = data["page"]
                if not page["has_more"]:
                    return list(streams.values())
                cursor = page.get("next_cursor")
                if not isinstance(cursor, str) or not cursor or cursor in cursors:
                    raise ValueError("Invalid Silo sessions cursor")
                cursors.add(cursor)
                params = {"limit": 100, "cursor": cursor}

    def _normalize_session(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        session_id = raw.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("Missing Silo playback session ID")

        ip = raw.get("client_ip") or ""
        location = raw.get("stream_location")
        if self.lan_networks and ip:
            is_lan = classify_lan(ip, self.lan_networks)
        elif location in ("local", "remote"):
            is_lan = location == "local"
        else:
            is_lan = is_private_ip(ip)

        method = raw.get("effective_play_method") or raw.get("play_method")
        decision = {"direct": "direct play", "remux": "direct stream",
                    "direct_stream": "direct stream", "transcode": "transcode"}.get(method)
        bitrate_kbps = (raw.get("stream_bitrate_kbps") or raw.get("target_bitrate_kbps")
                        or raw.get("source_bitrate_kbps") or 0)
        media_type = raw.get("media_type") or ""
        return self._finalize_stream({
            "session_key": session_id,
            "user_name": raw.get("profile_name") or raw.get("username") or "Unknown",
            "user_id": raw.get("user_id", ""),
            "media_type": "track" if media_type == "audio" else media_type,
            "media_title": raw.get("media_title"),
            "grandparent_title": raw.get("series_title"),
            "season_number": raw.get("season_number"),
            "episode_number": raw.get("episode_number"),
            "stream_bitrate_mbps": bitrate_kbps / 1000,
            "stream_bandwidth_mbps": 0.0,  # Session bitrates are not measured throughput.
            "quality_profile": raw.get("requested_video_resolution") or raw.get("source_video_resolution"),
            "transcode_decision": decision,
            "video_codec": raw.get("target_video_codec") or raw.get("source_video_codec"),
            "container": raw.get("source_container"),
            "state": "paused" if raw.get("is_paused") else "playing",
            "duration_seconds": raw.get("file_duration") or 0,
            "progress_seconds": raw.get("position_seconds") or 0,
            "player": raw.get("client_name") or "Unknown",
            "platform": raw.get("device_platform") or "Unknown",
            "ip_address": ip,
            "is_lan": is_lan,
        }, raw_session_id=session_id)