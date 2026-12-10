import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from engine import Store, next_entry_unix


class SignalLockTests(unittest.TestCase):
    def test_same_candle_keeps_direction_across_five_seconds(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(os.path.join(folder, "store.json"), salt="test-salt")
            first_click = datetime(2026, 12, 10, 13, 41, 20, tzinfo=timezone.utc)
            second_click = first_click + timedelta(seconds=5)

            first = store.issue("otc", "USD/PKR (OTC)", "M1", first_click)
            second = store.issue("otc", "USD/PKR (OTC)", "M1", second_click)

            self.assertEqual(first["entry_unix"], second["entry_unix"])
            self.assertEqual(first["direction"], second["direction"])
            self.assertFalse(first["repeat"])
            self.assertTrue(second["repeat"])
            self.assertIn(first["direction"], ("UP", "DOWN"))

    def test_next_candle_can_be_a_new_signal(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(os.path.join(folder, "store.json"), salt="test-salt")
            before = datetime(2026, 12, 10, 13, 41, 50, tzinfo=timezone.utc)
            after = datetime(2026, 12, 10, 13, 42, 1, tzinfo=timezone.utc)

            first = store.issue("otc", "USD/PKR (OTC)", "M1", before)
            second = store.issue("otc", "USD/PKR (OTC)", "M1", after)

            self.assertNotEqual(first["entry_unix"], second["entry_unix"])
            self.assertFalse(second["repeat"])

    def test_saved_direction_survives_new_store_instance(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "store.json")
            now = datetime(2026, 12, 10, 13, 41, 20, tzinfo=timezone.utc)
            original = Store(path, salt="test-salt").issue("live", "EUR/USD", "M5", now)
            reloaded = Store(path, salt="different-salt").issue(
                "live", "EUR/USD", "M5", now + timedelta(seconds=5)
            )
            self.assertEqual(original["direction"], reloaded["direction"])
            self.assertTrue(reloaded["repeat"])

    def test_other_pair_has_its_own_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(os.path.join(folder, "store.json"), salt="test-salt")
            now = datetime(2026, 12, 10, 13, 41, 20, tzinfo=timezone.utc)
            pkr = store.issue("otc", "USD/PKR (OTC)", "M1", now)
            eur = store.issue("otc", "EUR/USD (OTC)", "M1", now)
            self.assertFalse(eur["repeat"])
            self.assertEqual(pkr["entry_unix"], eur["entry_unix"])

    def test_entry_aligns_to_the_next_candle(self):
        now = datetime(2026, 12, 10, 13, 41, 20, tzinfo=timezone.utc)
        self.assertEqual(next_entry_unix(now, "M1"), int(datetime(2026, 12, 10, 13, 42, tzinfo=timezone.utc).timestamp()))
        self.assertEqual(next_entry_unix(now, "M5"), int(datetime(2026, 12, 10, 13, 45, tzinfo=timezone.utc).timestamp()))

    def test_allow_list_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(os.path.join(folder, "store.json"))
            store.allow_user(99, "Zain", "zain")
            self.assertTrue(store.is_allowed_id(99))
            self.assertTrue(store.remove_user(99))
            self.assertFalse(store.is_allowed_id(99))


if __name__ == "__main__":
    unittest.main()
