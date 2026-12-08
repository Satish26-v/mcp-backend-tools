import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from mcp_server.fleet import Device, Fleet, generate_fleet, slope


def make_device(device_id: str, signal: list[float], errors: list[float]) -> Device:
    return Device(
        id=device_id,
        model="Home Gateway",
        region="us-east",
        firmware="4.1.x",
        telemetry={
            "signal_dbm": signal,
            "error_rate_pct": errors,
            "cpu_pct": [30.0] * len(signal),
            "temp_c": [40.0] * len(signal),
        },
    )


class TestFleet(unittest.TestCase):
    def test_generated_fleet_is_deterministic(self):
        a = generate_fleet(50, seed=7)
        b = generate_fleet(50, seed=7)
        self.assertEqual([d.id for d in a], [d.id for d in b])
        self.assertEqual(a[0].telemetry, b[0].telemetry)

    def test_status_is_derived_from_telemetry(self):
        healthy = make_device("D1", [-55.0] * 24, [0.5] * 24)
        dead = make_device("D2", [-85.0] * 24, [0.5] * 24)
        self.assertEqual(healthy.status, "online")
        self.assertEqual(dead.status, "offline")

    def test_slope_sign(self):
        self.assertGreater(slope([1.0, 2.0, 3.0, 4.0]), 0)
        self.assertLess(slope([4.0, 3.0, 2.0, 1.0]), 0)
        self.assertAlmostEqual(slope([2.0, 2.0, 2.0]), 0.0)

    def test_degrading_device_alerts_stable_device_does_not(self):
        declining = [-55.0 - 0.5 * i for i in range(24)]
        climbing_errors = [0.5 + 0.15 * i for i in range(24)]
        fleet = Fleet(
            [
                make_device("BAD-1", declining, [0.5] * 24),
                make_device("BAD-2", [-58.0] * 24, climbing_errors),
                make_device("OK-1", [-57.0] * 24, [0.6] * 24),
            ]
        )
        alerted = {a["device_id"] for a in fleet.degradation_alerts()}
        self.assertEqual(alerted, {"BAD-1", "BAD-2"})

    def test_unknown_device_raises(self):
        fleet = Fleet.sample(10)
        with self.assertRaises(KeyError):
            fleet.device_health("DEV-99999")

    def test_trends_reject_unknown_metric(self):
        fleet = Fleet.sample(10)
        with self.assertRaises(ValueError):
            fleet.telemetry_trends("DEV-00001", "not_a_metric")


if __name__ == "__main__":
    unittest.main()
