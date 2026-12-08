"""Payment links and processed webhook events survive a 'restart' when RECOVERX_DB_PATH is set."""
import os
import tempfile
import unittest
from unittest import mock

from recoverx.payments.store import PaymentLinkStore, SeenWebhookEvents

RECORD = {"transaction_id": "T1", "link_id": "plink_1", "short_url": "https://rzp.io/i/a", "status": "created", "paid_at": None}


class TestPersistence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "nested", "rx.db")
        env = mock.patch.dict(os.environ, {"RECOVERX_DB_PATH": self.path})
        env.start()
        self.addCleanup(env.stop)

    def test_link_survives_a_new_store_instance(self):
        PaymentLinkStore()["T1"] = dict(RECORD)
        reloaded = PaymentLinkStore()  # fresh process memory
        self.assertEqual(reloaded.get("T1")["link_id"], "plink_1")

    def test_status_update_is_persisted_only_after_save(self):
        store = PaymentLinkStore()
        store["T1"] = dict(RECORD)
        store["T1"]["status"] = "paid"
        store.save("T1")
        self.assertEqual(PaymentLinkStore().get("T1")["status"], "paid")

    def test_webhook_event_ids_survive_restart(self):
        SeenWebhookEvents().add("evt_9")
        self.assertIn("evt_9", SeenWebhookEvents())
        self.assertNotIn("evt_other", SeenWebhookEvents())

    def test_missing_record_returns_none_and_keyerror(self):
        store = PaymentLinkStore()
        self.assertIsNone(store.get("nope"))
        with self.assertRaises(KeyError):
            store["nope"]

    def test_clear_empties_memory_and_disk(self):
        store = PaymentLinkStore()
        store["T1"] = dict(RECORD)
        store.clear()
        self.assertIsNone(PaymentLinkStore().get("T1"))

    def test_without_env_var_nothing_touches_disk(self):
        with mock.patch.dict(os.environ, {"RECOVERX_DB_PATH": ""}):
            store = PaymentLinkStore()
            store["T2"] = dict(RECORD)
            self.assertEqual(store.get("T2")["link_id"], "plink_1")
            self.assertIsNone(PaymentLinkStore().get("T2"))  # new instance, no db: gone
        self.assertFalse(os.path.exists(self.path))


if __name__ == "__main__":
    unittest.main()
