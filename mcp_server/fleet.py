"""Device-fleet data layer.

In production these tools sit in front of the device platform's backend
services — a fleet of 50,000+ devices — and read live telemetry. Here
the fleet is deterministic mock data (seeded, sample scale: 500 devices)
so the server runs and tests anywhere. The tool semantics are the real
ones:

* status is derived from telemetry, not stored as a label;
* a *degradation alert* is a device whose telemetry trend is heading
  toward failure — the signal used for proactive remediation before the
  device actually goes down.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

METRICS = ("signal_dbm", "error_rate_pct", "cpu_pct", "temp_c")
SERIES_POINTS = 24  # hourly points per metric

MODELS = ["Home Gateway", "Connect Pro", "Signal Max", "Home Hub", "Wave Router"]
REGIONS = ["us-east", "us-central", "us-west", "us-south"]

# Platform services the health tool reports on (sample data).
SERVICES = [
    {"name": "api-gateway", "status": "healthy"},
    {"name": "device-ingestion", "status": "healthy"},
    {"name": "telemetry-pipeline", "status": "healthy"},
    {"name": "billing-sync", "status": "healthy"},
    {"name": "ota-updates", "status": "degraded"},
]


@dataclass
class Device:
    id: str
    model: str
    region: str
    firmware: str
    telemetry: dict[str, list[float]] = field(default_factory=dict)

    @property
    def status(self) -> str:
        """Derived from the latest telemetry, like the real platform."""
        if not self.telemetry:
            return "unknown"
        signal = self.telemetry["signal_dbm"][-1]
        errors = self.telemetry["error_rate_pct"][-1]
        if signal <= -78 or errors >= 8.0:
            return "offline"
        if signal <= -68 or errors >= 3.0:
            return "degraded"
        return "online"


def _series(rng: random.Random, base: float, noise: float, drift: float = 0.0) -> list[float]:
    return [round(base + drift * i + rng.uniform(-noise, noise), 2) for i in range(SERIES_POINTS)]


def generate_fleet(count: int = 500, seed: int = 42) -> list[Device]:
    """Deterministic sample fleet. ~4% of devices are seeded with a
    degrading trend so the alert tool has something real to find."""
    rng = random.Random(seed)
    devices: list[Device] = []
    for i in range(count):
        degrading = rng.random() < 0.04
        signal_drift = -0.45 if degrading else rng.uniform(-0.03, 0.03)
        error_drift = 0.16 if degrading else rng.uniform(-0.01, 0.01)
        telemetry = {
            "signal_dbm": _series(rng, -58.0, 1.6, signal_drift),
            "error_rate_pct": _series(rng, 0.7, 0.35, error_drift),
            "cpu_pct": _series(rng, 34.0, 6.0),
            "temp_c": _series(rng, 41.0, 2.5),
        }
        devices.append(
            Device(
                id=f"DEV-{i + 1:05d}",
                model=rng.choice(MODELS),
                region=rng.choice(REGIONS),
                firmware=f"{rng.randint(3, 5)}.{rng.randint(0, 9)}.x",
                telemetry=telemetry,
            )
        )
    return devices


def slope(values: list[float]) -> float:
    """Least-squares slope per step — the trend in one number."""
    n = len(values)
    if n < 2:
        return 0.0
    mean_x = (n - 1) / 2
    mean_y = sum(values) / n
    num = sum((i - mean_x) * (v - mean_y) for i, v in enumerate(values))
    den = sum((i - mean_x) ** 2 for i in range(n))
    return num / den if den else 0.0


# (degraded, offline) thresholds per alerting metric — the same bands
# Device.status derives from, so an alert's projection and the status
# it is heading for can never disagree.
ALERT_THRESHOLDS = {
    "signal_dbm": (-68.0, -78.0),
    "error_rate_pct": (3.0, 8.0),
}


def projected_hours_to_threshold(metric: str, current: float, slope_per_hour: float) -> float:
    """Hours until the trend crosses the next status threshold.

    The next threshold is the degraded band while the device is still
    online, the offline band once it is degraded, and 0 once it is
    already past both. A slope pointing away from the threshold never
    crosses it, so it projects to infinity rather than a negative ETA.
    """
    degraded, offline = ALERT_THRESHOLDS[metric]
    # signal falls toward its thresholds; error rate climbs toward its.
    if metric == "signal_dbm":
        if current <= offline:
            return 0.0
        target = degraded if current > degraded else offline
        if slope_per_hour >= 0:
            return float("inf")
        return (current - target) / abs(slope_per_hour)
    if current >= offline:
        return 0.0
    target = degraded if current < degraded else offline
    if slope_per_hour <= 0:
        return float("inf")
    return (target - current) / slope_per_hour


@dataclass(frozen=True)
class Alert:
    device_id: str
    metric: str
    slope_per_hour: float
    current: float
    detail: str

    @property
    def projected_hours(self) -> float:
        return projected_hours_to_threshold(self.metric, self.current, self.slope_per_hour)

    def to_dict(self) -> dict:
        hours = self.projected_hours
        return {
            "device_id": self.device_id,
            "metric": self.metric,
            "slope_per_hour": round(self.slope_per_hour, 3),
            "current": self.current,
            "projected_hours_to_threshold": None if hours == float("inf") else round(hours, 1),
            "detail": self.detail,
        }


class Fleet:
    def __init__(self, devices: list[Device]) -> None:
        self._devices = {d.id: d for d in devices}

    @classmethod
    def sample(cls, count: int = 500, seed: int = 42) -> "Fleet":
        return cls(generate_fleet(count, seed))

    def __len__(self) -> int:
        return len(self._devices)

    def get(self, device_id: str) -> Device:
        try:
            return self._devices[device_id]
        except KeyError:
            raise KeyError(f"unknown device {device_id!r}") from None

    # -- tool implementations ------------------------------------------
    def fleet_status(self) -> dict:
        by_status: dict[str, int] = {}
        by_region: dict[str, int] = {}
        for device in self._devices.values():
            by_status[device.status] = by_status.get(device.status, 0) + 1
            by_region[device.region] = by_region.get(device.region, 0) + 1
        return {
            "total_devices": len(self._devices),
            "by_status": by_status,
            "by_region": by_region,
            "note": "sample fleet (500 devices) standing in for the production fleet",
        }

    def device_health(self, device_id: str) -> dict:
        device = self.get(device_id)
        return {
            "device_id": device.id,
            "model": device.model,
            "region": device.region,
            "firmware": device.firmware,
            "status": device.status,
            "latest_telemetry": {
                metric: series[-1] for metric, series in device.telemetry.items()
            },
        }

    def telemetry_trends(self, device_id: str, metric: str, points: int = 24) -> dict:
        if metric not in METRICS:
            raise ValueError(f"unknown metric {metric!r}; expected one of {METRICS}")
        device = self.get(device_id)
        series = device.telemetry[metric][-points:]
        return {
            "device_id": device.id,
            "metric": metric,
            "points": series,
            "slope_per_hour": round(slope(series), 3),
            "min": min(series),
            "max": max(series),
            "latest": series[-1],
        }

    def degradation_alerts(self, limit: int = 20) -> list[dict]:
        """Devices trending toward failure, worst first.

        A device alerts when its signal is falling fast enough to cross
        the degraded band soon, or its error rate is climbing steadily —
        the two trend signals used for proactive remediation.
        """
        alerts: list[Alert] = []
        for device in self._devices.values():
            signal = device.telemetry["signal_dbm"]
            s = slope(signal)
            if s <= -0.25:
                alerts.append(
                    Alert(
                        device.id,
                        "signal_dbm",
                        s,
                        signal[-1],
                        "signal strength falling steadily; projected to cross "
                        "the degraded threshold if the trend continues",
                    )
                )
            errors = device.telemetry["error_rate_pct"]
            e = slope(errors)
            if e >= 0.08:
                alerts.append(
                    Alert(
                        device.id,
                        "error_rate_pct",
                        e,
                        errors[-1],
                        "error rate climbing steadily over the last 24 hours",
                    )
                )
        # Soonest crossing first. Sorting by raw slope mixed units
        # (dBm/hour vs %/hour), so a slow signal drift outranked an
        # error rate about to cross; time-to-threshold is comparable.
        alerts.sort(key=lambda a: a.projected_hours)
        return [a.to_dict() for a in alerts[:limit]]

    def service_health(self, service: str | None = None) -> dict:
        if service is None:
            return {"services": SERVICES}
        for entry in SERVICES:
            if entry["name"] == service:
                return entry
        raise KeyError(f"unknown service {service!r}")
