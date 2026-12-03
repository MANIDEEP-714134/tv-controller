"""Read the Pi's TV power and optional daily schedule from Firebase RTDB."""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class FirebaseTvControl:
    def __init__(self, config_path: Path, poll_seconds: float = 5.0):
        config = json.loads(config_path.read_text(encoding="utf-8"))
        private_path = config_path.with_name("firebase_config.private.json")
        private = (
            json.loads(private_path.read_text(encoding="utf-8"))
            if private_path.is_file() else {}
        )
        self.database_url = str(
            private.get("database_url", config["database_url"])
        ).rstrip("/")
        if not self.database_url.startswith("https://"):
            raise ValueError("Firebase database_url must start with https://")
        self.auth_token = str(
            os.environ.get("FIREBASE_AUTH_TOKEN")
            or private.get("auth_token", config.get("auth_token", ""))
        ).strip()
        self.poll_seconds = max(2.0, float(config.get("poll_seconds", poll_seconds)))
        self._lock = threading.Lock()
        self._power = False
        self._source = "waiting for Firebase"
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._last_error = None
        self._has_success = False
        self._schedule_error = None

    @property
    def power(self) -> bool:
        with self._lock:
            return self._power

    @property
    def source(self) -> str:
        with self._lock:
            return self._source

    def _get(self, node: str):
        url = f"{self.database_url}/{node}.json"
        if self.auth_token:
            url += "?" + urlencode({"auth": self.auth_token})
        request = Request(url, headers={"Accept": "application/json"})
        with urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))

    @staticmethod
    def _scheduled_power(schedule, manual_power: bool) -> tuple[bool, str]:
        if isinstance(schedule, dict):
            entries = list(schedule.values())
        elif isinstance(schedule, list):
            entries = schedule
        else:
            entries = []

        parsed = []
        for item in entries:
            if not isinstance(item, dict):
                continue
            action = str(item.get("action", "")).strip().lower()
            clock = str(item.get("time", "")).strip()
            if action not in ("on", "off"):
                continue
            try:
                parsed_time = datetime.strptime(clock, "%H:%M").time()
            except ValueError:
                continue
            minute = parsed_time.hour * 60 + parsed_time.minute
            parsed.append((minute, action))

        if not parsed:
            return manual_power, "tvControl/power"

        parsed.sort()
        now = datetime.now().astimezone()
        now_minute = now.hour * 60 + now.minute
        previous_events = [event for event in parsed if event[0] <= now_minute]
        minute, action = previous_events[-1] if previous_events else parsed[-1]
        return action == "on", f"schedule {action} at {minute // 60:02d}:{minute % 60:02d}"

    def _poll_once(self) -> None:
        power_data = self._get("tvControl")
        if not isinstance(power_data, dict) or not isinstance(power_data.get("power"), bool):
            raise ValueError("Firebase tvControl/power must be true or false")
        manual_power = power_data["power"]
        try:
            schedule = self._get("schedule")
            self._schedule_error = None
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            schedule = None
            message = str(exc)
            if message != self._schedule_error:
                print(f"Firebase schedule unavailable; using tvControl/power: {message}",
                      flush=True)
                self._schedule_error = message
        power, source = self._scheduled_power(schedule, manual_power)
        with self._lock:
            changed = power != self._power
            self._power = power
            self._source = source
        if changed or self._last_error or not self._has_success:
            print(f"Firebase TV power: {'ON' if power else 'OFF'} ({source})", flush=True)
        self._last_error = None
        self._has_success = True

    def _poll_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._poll_once()
            except (HTTPError, URLError, TimeoutError, OSError, ValueError, KeyError) as exc:
                message = str(exc)
                if message != self._last_error:
                    print(f"Firebase control unavailable; keeping last power state: {message}",
                          flush=True)
                    self._last_error = message
            self._stop.wait(self.poll_seconds)

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2)
