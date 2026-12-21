"""Fail-closed MQTT authentication mode validation."""
import unittest
from unittest.mock import Mock, patch

from bridge import mqtt_authentication_active
from mqtt_adapter import PahoMQTT


class MQTTAuthConfigTests(unittest.TestCase):
    def test_authentication_requires_both_credentials_and_non_anonymous_mode(self):
        self.assertTrue(mqtt_authentication_active("bridge-user", "test-pass", False))
        for username, password, allow_anonymous in (
            (None, None, False), ("bridge-user", None, False),
            (None, "test-pass", False), ("bridge-user", "test-pass", True),
        ):
            with self.subTest(username=bool(username), password=bool(password),
                              anonymous=allow_anonymous):
                self.assertFalse(mqtt_authentication_active(
                    username, password, allow_anonymous))

    def test_mqtt_adapter_sets_credentials_only_when_given(self):
        auth_client = Mock()
        with patch("mqtt_adapter.mqtt.Client", return_value=auth_client):
            PahoMQTT("unused", username="bridge-user", password="test-pass")
        auth_client.username_pw_set.assert_called_once_with("bridge-user", "test-pass")

        anonymous_client = Mock()
        with patch("mqtt_adapter.mqtt.Client", return_value=anonymous_client):
            PahoMQTT("unused")
        anonymous_client.username_pw_set.assert_not_called()


if __name__ == "__main__":
    unittest.main()
