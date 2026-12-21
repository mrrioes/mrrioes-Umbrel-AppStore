"""Fail-closed MQTT authentication mode validation."""
import unittest
from unittest.mock import Mock

from mqtt_adapter import (PahoMQTT, parse_mqtt_allow_anonymous,
                          resolve_mqtt_credentials, validate_mqtt_configuration)


class MQTTAuthConfigTests(unittest.TestCase):
    def test_authentication_is_the_default_and_requires_both_fields(self):
        self.assertFalse(parse_mqtt_allow_anonymous("false"))
        self.assertEqual(resolve_mqtt_credentials(False, "bridge-user", "test-pass"),
                         ("bridge-user", "test-pass"))
        for username, password in ((None, None), ("bridge-user", None), (None, "test-pass")):
            with self.subTest(username=bool(username), password=bool(password)):
                with self.assertRaises(ValueError):
                    resolve_mqtt_credentials(False, username, password)

    def test_anonymous_mode_requires_explicit_opt_in_and_empty_credentials(self):
        self.assertTrue(parse_mqtt_allow_anonymous("true"))
        self.assertEqual(resolve_mqtt_credentials(True), (None, None))
        with self.assertRaises(ValueError):
            resolve_mqtt_credentials(True, "bridge-user", "test-pass")

    def test_ambiguous_flag_is_rejected(self):
        for value in ("", "yes", "1", "enabled"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "explicitly"):
                    parse_mqtt_allow_anonymous(value)

    def test_anonymous_mode_rejects_switch_flag_or_target_before_client_exists(self):
        for enabled, target in ((True, ""), (False, "test-ankerctl")):
            with self.subTest(enabled=enabled, target=bool(target)):
                with self.assertRaisesRegex(ValueError, "status-only"):
                    validate_mqtt_configuration(True, None, None, enabled, target)
                with self.assertRaises(ValueError):
                    PahoMQTT("unused", allow_anonymous=True,
                             enable_switches=enabled, switchable_app_id=target)

    def test_anonymous_client_never_sets_authentication(self):
        adapter = PahoMQTT("unused", allow_anonymous=True)
        spy = Mock(wraps=adapter.client.username_pw_set)
        adapter.client.username_pw_set = spy
        self.assertTrue(adapter.allow_anonymous)
        spy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
