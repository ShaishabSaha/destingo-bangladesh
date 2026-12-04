import json
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from core.testing import PW, make_company, make_passenger
from tracking.eta import estimate_eta
from tracking.models import LocationUpdate
from tracking.services import DELAYED, LIVE, UNAVAILABLE, bus_state, freshness
from transport.models import Bus, CrowdStatus
from transport.services import latest_crowd, set_crowd


class IngestionTests(TestCase):
    URL = "/tracking/api/location/"

    def setUp(self):
        cache.clear()
        self.w = make_company()
        self.driver = self.w["driver"]
        self.bus = self.w["bus"]

    def send(self, payload, user=None):
        self.client.force_login(user or self.driver)
        return self.client.post(self.URL, data=json.dumps(payload), content_type="application/json")

    def test_driver_update_is_stored_against_assigned_bus(self):
        r = self.send({"latitude": 23.78, "longitude": 90.34, "accuracy_m": 12})
        self.assertEqual(r.status_code, 201)
        update = LocationUpdate.objects.get()
        self.assertEqual((update.bus_id, update.driver_id), (self.bus.pk, self.driver.pk))

    def test_client_supplied_bus_id_is_ignored(self):
        other = make_company("Beta", "op_beta")
        r = self.send({"latitude": 23.78, "longitude": 90.34, "bus_id": other["bus"].bus_id, "bus": other["bus"].pk})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(LocationUpdate.objects.get().bus_id, self.bus.pk)

    def test_passenger_and_operator_cannot_send_locations(self):
        self.assertEqual(self.send({"latitude": 1, "longitude": 1}, make_passenger()).status_code, 403)
        self.assertEqual(self.send({"latitude": 1, "longitude": 1}, self.w["owner"]).status_code, 403)
        self.assertEqual(LocationUpdate.objects.count(), 0)

    def test_anonymous_rejected(self):
        self.client.logout()
        r = self.client.post(self.URL, data="{}", content_type="application/json")
        self.assertIn(r.status_code, (401, 403))

    def test_unassigned_driver_rejected(self):
        loose = User.objects.create_user("loose", password=PW, role="driver", company=self.w["company"])
        self.assertEqual(self.send({"latitude": 23.7, "longitude": 90.3}, loose).status_code, 403)

    def test_driver_of_unapproved_company_rejected(self):
        self.w["company"].status = "suspended"
        self.w["company"].save()
        self.assertEqual(self.send({"latitude": 23.7, "longitude": 90.3}).status_code, 403)

    def test_coordinate_ranges_validated(self):
        self.assertEqual(self.send({"latitude": 91, "longitude": 90}).status_code, 400)
        self.assertEqual(self.send({"latitude": 23, "longitude": 181}).status_code, 400)
        self.assertEqual(self.send({"latitude": "abc", "longitude": 90}).status_code, 400)
        self.assertEqual(LocationUpdate.objects.count(), 0)

    def test_old_and_future_timestamps_rejected(self):
        old = (timezone.now() - timedelta(minutes=10)).isoformat()
        future = (timezone.now() + timedelta(minutes=10)).isoformat()
        self.assertEqual(self.send({"latitude": 23.7, "longitude": 90.3, "recorded_at": old}).status_code, 400)
        self.assertEqual(self.send({"latitude": 23.7, "longitude": 90.3, "recorded_at": future}).status_code, 400)

    def test_poor_accuracy_rejected(self):
        self.assertEqual(self.send({"latitude": 23.7, "longitude": 90.3, "accuracy_m": 5000}).status_code, 400)

    def test_too_fast_updates_rate_limited(self):
        self.assertEqual(self.send({"latitude": 23.7, "longitude": 90.3}).status_code, 201)
        self.assertEqual(self.send({"latitude": 23.7, "longitude": 90.3}).status_code, 429)

    def test_request_rate_limit(self):
        with mock.patch("core.ratelimit.is_limited", return_value=True):
            self.assertEqual(self.send({"latitude": 23.7, "longitude": 90.3}).status_code, 429)


class FreshnessTests(TestCase):
    def setUp(self):
        self.w = make_company()
        self.bus = self.w["bus"]

    def fix(self, age_seconds):
        u = LocationUpdate.objects.create(bus=self.bus, driver=self.w["driver"], latitude=23.78, longitude=90.34, recorded_at=timezone.now())
        LocationUpdate.objects.filter(pk=u.pk).update(received_at=timezone.now() - timedelta(seconds=age_seconds))

    def test_never_received_is_unavailable_with_no_coordinates(self):
        s = bus_state(self.bus)
        self.assertEqual(s["state"], UNAVAILABLE)
        self.assertIsNone(s["latitude"])
        self.assertIn("No location received", s["label"])

    def test_live_delayed_unavailable_thresholds(self):
        now = timezone.now()
        self.assertEqual(freshness(now - timedelta(seconds=10), now)[0], LIVE)
        self.assertEqual(freshness(now - timedelta(seconds=61), now)[0], DELAYED)
        self.assertEqual(freshness(now - timedelta(seconds=2000), now)[0], UNAVAILABLE)
        self.assertEqual(freshness(None)[0], UNAVAILABLE)

    def test_state_by_age(self):
        self.fix(5)
        self.assertEqual(bus_state(self.bus)["state"], LIVE)
        LocationUpdate.objects.update(received_at=timezone.now() - timedelta(seconds=300))
        s = bus_state(self.bus)
        self.assertEqual(s["state"], DELAYED)
        self.assertIn("out of date", s["label"])
        LocationUpdate.objects.update(received_at=timezone.now() - timedelta(hours=3))
        s = bus_state(self.bus)
        self.assertEqual(s["state"], UNAVAILABLE)
        self.assertIsNone(s["latitude"])  # stale-too-long coordinates are never shown

    def test_latest_api_requires_login_and_reports_status(self):
        url = f"/tracking/api/buses/{self.bus.bus_id}/"
        self.assertIn(self.client.get(url).status_code, (401, 403))
        self.client.force_login(make_passenger())
        data = self.client.get(url).json()
        self.assertEqual(data["state"], UNAVAILABLE)
        self.assertEqual(data["crowd_text"], "Crowd information unavailable")
        self.fix(3)
        data = self.client.get(url).json()
        self.assertEqual(data["state"], LIVE)
        self.assertEqual(data["latitude"], 23.78)

    def test_non_operational_bus_hidden_from_passengers(self):
        self.bus.is_active = False
        self.bus.save()
        self.client.force_login(make_passenger())
        self.assertEqual(self.client.get(f"/tracking/api/buses/{self.bus.bus_id}/").status_code, 403)
        self.client.force_login(self.w["owner"])
        self.assertEqual(self.client.get(f"/tracking/api/buses/{self.bus.bus_id}/").status_code, 200)


class EtaTests(TestCase):
    def setUp(self):
        self.w = make_company()
        self.bus, self.stop = self.w["bus"], self.w["stops"][3]

    def live_fix(self):
        LocationUpdate.objects.create(bus=self.bus, driver=self.w["driver"], latitude=23.78, longitude=90.34, recorded_at=timezone.now())

    @override_settings(BARIKOI_API_KEY="")
    def test_unavailable_without_key(self):
        self.live_fix()
        r = estimate_eta(self.bus, self.stop)
        self.assertFalse(r["available"])
        self.assertIn("not configured", r["reason"])

    @override_settings(BARIKOI_API_KEY="k")
    def test_unavailable_without_live_location(self):
        with mock.patch("tracking.eta.urllib.request.urlopen") as net:
            r = estimate_eta(self.bus, self.stop)
        self.assertFalse(r["available"])
        net.assert_not_called()  # no network call, no invented estimate

    @override_settings(BARIKOI_API_KEY="k")
    def test_available_only_with_live_fix_and_provider_answer(self):
        self.live_fix()
        cache.clear()
        fake = mock.MagicMock()
        fake.__enter__.return_value = fake
        fake.read.return_value = json.dumps({"routes": [{"duration": 600, "distance": 4200}]}).encode()
        with mock.patch("tracking.eta.urllib.request.urlopen", return_value=fake):
            r = estimate_eta(self.bus, self.stop)
        self.assertTrue(r["available"])
        self.assertTrue(r["estimate"])
        self.assertEqual(r["minutes"], 10)

    @override_settings(BARIKOI_API_KEY="k")
    def test_provider_failure_is_reported_not_invented(self):
        import urllib.error

        self.live_fix()
        cache.clear()
        with mock.patch("tracking.eta.urllib.request.urlopen", side_effect=urllib.error.URLError("down")):
            r = estimate_eta(self.bus, self.stop)
        self.assertFalse(r["available"])


class CrowdTests(TestCase):
    def setUp(self):
        cache.clear()
        self.w = make_company()

    def test_missing_and_stale_crowd_is_unavailable(self):
        self.assertIsNone(latest_crowd(self.w["bus"]))
        set_crowd(self.w["bus"], "crowded", self.w["driver"])
        self.assertEqual(latest_crowd(self.w["bus"]).level, "crowded")
        CrowdStatus.objects.update(reported_at=timezone.now() - timedelta(hours=2))
        self.assertIsNone(latest_crowd(self.w["bus"]))

    def test_invalid_level_rejected(self):
        with self.assertRaises(ValueError):
            set_crowd(self.w["bus"], "packed", self.w["driver"])

    def test_driver_api_updates_own_bus_only(self):
        self.client.force_login(self.w["driver"])
        r = self.client.post("/tracking/api/crowd/", data=json.dumps({"level": "moderate"}), content_type="application/json")
        self.assertEqual(r.status_code, 201)
        self.client.force_login(make_passenger())
        r = self.client.post("/tracking/api/crowd/", data=json.dumps({"level": "less"}), content_type="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(CrowdStatus.objects.count(), 1)
