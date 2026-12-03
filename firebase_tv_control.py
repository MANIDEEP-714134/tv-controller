"""Read the Pi's TV power and optional daily schedule from Firebase RTDB."""
from __future__ import annotations

from datetime import datetime, timedelta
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
        self._brightness_mode = "auto"
        self._manual_brightness = 100.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._last_error = None
        self._has_success = False
        self._schedule_error = None
        self._last_manual_power = None
        self._schedule_signature = None
        self._schedule_event = None
        self._manual_override = None
        self._schedule_write_error = None

    @property
    def power(self) -> bool:
        with self._lock:
            return self._power

    @property
    def source(self) -> str:
        with self._lock:
            return self._source

    @property
    def brightness_mode(self) -> str:
        with self._lock:
            return self._brightness_mode

    @property
    def manual_brightness(self) -> float:
        with self._lock:
            return self._manual_brightness

    def _get(self, node: str):
        url = f"{self.database_url}/{node}.json"
        if self.auth_token:
            url += "?" + urlencode({"auth": self.auth_token})
        request = Request(url, headers={"Accept": "application/json"})
        with urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))

    def _write_power(self, power: bool) -> None:
        url = f"{self.database_url}/tvControl/power.json"
        if self.auth_token:
            url += "?" + urlencode({"auth": self.auth_token})
        request = Request(
            url,
            data=json.dumps(power).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        with urlopen(request, timeout=5) as response:
            response.read()

    @staticmethod
    def _scheduled_power(schedule, manual_power: bool):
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

        parsed.sort()
        signature = tuple(parsed)
        if not parsed:
            return manual_power, "tvControl/power", None, signature

        now = datetime.now().astimezone()
        occurrences = []
        for minute, action in parsed:
            occurrence = now.replace(
                hour=minute // 60, minute=minute % 60, second=0, microsecond=0
            )
            if occurrence > now:
                occurrence -= timedelta(days=1)
            occurrences.append((occurrence, minute, action))
        occurrence, minute, action = max(occurrences)
        event_key = (occurrence.date().isoformat(), minute, action)
        return (
            action == "on",
            f"schedule {action} at {minute // 60:02d}:{minute % 60:02d}",
            event_key,
            signature,
        )

    def _poll_once(self) -> None:
        power_data = self._get("tvControl")
        if not isinstance(power_data, dict) or not isinstance(power_data.get("power"), bool):
            raise ValueError("Firebase tvControl/power must be true or false")
        manual_power = power_data["power"]
        brightness_mode = str(power_data.get("brightnessMode", "auto")).strip().lower()
        if brightness_mode not in ("auto", "manual"):
            brightness_mode = "auto"
        try:
            manual_brightness = float(power_data.get("brightness", 100))
        except (TypeError, ValueError):
            manual_brightness = 100.0
        manual_brightness = max(0.0, min(100.0, manual_brightness))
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
        schedule_power, schedule_source, event_key, signature = (
            self._scheduled_power(schedule, manual_power)
        )
        manual_changed = (
            self._last_manual_power is not None
            and manual_power != self._last_manual_power
        )
        schedule_advanced = (
            signature != self._schedule_signature
            or event_key != self._schedule_event
        )
        if event_key is None:
            self._manual_override = None
            power, source = manual_power, "tvControl/power"
        else:
            if schedule_advanced:
                self._manual_override = None
                if manual_power != schedule_power:
                    try:
                        self._write_power(schedule_power)
                        manual_power = schedule_power
                        self._schedule_write_error = None
                    except (HTTPError, URLError, TimeoutError, OSError) as exc:
                        message = str(exc)
                        if message != self._schedule_write_error:
                            print(
                                "Could not sync schedule to tvControl/power; "
                                f"Firebase must allow writes: {message}",
                                flush=True,
                            )
                            self._schedule_write_error = message
            elif manual_changed:
                self._manual_override = manual_power
            if self._manual_override is not None:
                power, source = self._manual_override, "manual override"
            else:
                power, source = schedule_power, schedule_source
        self._last_manual_power = manual_power
        self._schedule_signature = signature
        self._schedule_event = event_key
        with self._lock:
            changed = (
                power != self._power
                or brightness_mode != self._brightness_mode
                or manual_brightness != self._manual_brightness
            )
            self._power = power
            self._source = source
            self._brightness_mode = brightness_mode
            self._manual_brightness = manual_brightness
        if changed or self._last_error or not self._has_success:
            print(
                f"Firebase TV power: {'ON' if power else 'OFF'} ({source}) | "
                f"Brightness: {brightness_mode} "
                f"({manual_brightness:.0f}% manual value)",
                flush=True,
            )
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
