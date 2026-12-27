import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from mcp_server.fleet import Device, Fleet, generate_fleet, projected_hours_to_threshold, slope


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




class TestProjectedHours(unittest.TestCase):
    def test_signal_eta_to_degraded_band(self):
        # -60 dBm falling 0.5/hour crosses -68 in 16 hours.
        self.assertAlmostEqual(projected_hours_to_threshold("signal_dbm", -60.0, -0.5), 16.0)

    def test_signal_already_degraded_targets_offline_band(self):
        # -70 is past degraded (-68); next crossing is offline (-78): 16h at 0.5/hr.
        self.assertAlmostEqual(projected_hours_to_threshold("signal_dbm", -70.0, -0.5), 16.0)

    def test_error_eta_and_already_offline_is_zero(self):
        self.assertAlmostEqual(projected_hours_to_threshold("error_rate_pct", 1.0, 0.25), 8.0)
        self.assertEqual(projected_hours_to_threshold("error_rate_pct", 9.0, 0.25), 0.0)
        self.assertEqual(projected_hours_to_threshold("signal_dbm", -80.0, -0.5), 0.0)

    def test_slope_away_from_threshold_never_crosses(self):
        self.assertEqual(projected_hours_to_threshold("signal_dbm", -60.0, 0.5), float("inf"))
        self.assertEqual(projected_hours_to_threshold("error_rate_pct", 1.0, -0.1), float("inf"))

    def test_alerts_sorted_soonest_crossing_first_across_metrics(self):
        # Slow signal drift (big |slope|, crossing in ~40h) vs error rate
        # crossing in ~5h: the error alert must come first.
        slow_signal = [-58.0 - 0.25 * i for i in range(24)]  # ends -63.75, ~17h to -68
        fast_errors = [0.5 + 0.1 * i for i in range(24)]  # ends 2.8, ~2h to 3.0
        fleet = Fleet([
            make_device("SLOW-SIGNAL", slow_signal, [0.5] * 24),
            make_device("FAST-ERRORS", [-57.0] * 24, fast_errors),
        ])
        alerts = fleet.degradation_alerts()
        self.assertEqual(alerts[0]["device_id"], "FAST-ERRORS")
        self.assertLess(
            alerts[0]["projected_hours_to_threshold"],
            alerts[1]["projected_hours_to_threshold"],
        )

    def test_alert_dict_carries_projection(self):
        declining = [-55.0 - 0.5 * i for i in range(24)]  # ends -66.5, 3h to -68
        fleet = Fleet([make_device("BAD-1", declining, [0.5] * 24)])
        (alert,) = fleet.degradation_alerts()
        self.assertAlmostEqual(alert["projected_hours_to_threshold"], 3.0, places=1)


if __name__ == "__main__":
    unittest.main()
