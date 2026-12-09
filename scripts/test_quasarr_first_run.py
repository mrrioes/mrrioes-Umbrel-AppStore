import importlib.util
import re
import unittest
from pathlib import Path
from unittest.mock import Mock


spec = importlib.util.spec_from_file_location(
    "quasarr_startup", Path(__file__).resolve().parents[1] / "mrrioes-quasarr/startup.py"
)
startup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(startup)


class QuasarrFirstRunTests(unittest.TestCase):
    def test_key_saved_before_protected_wizard_opens(self):
        state = {}
        config = Mock()
        config.get.side_effect = state.get
        config.save.side_effect = state.__setitem__

        def wizard():
            self.assertIsNotNone(re.fullmatch(r"[a-f0-9]{64}", state.get("key", "")))
            return "wizard"

        self.assertEqual(startup.with_setup_key(wizard, Mock(return_value=config))(), "wizard")
        config.save.assert_called_once()

    def test_existing_key_is_not_rotated(self):
        config = Mock()
        config.get.return_value = "existing-key"
        wizard = Mock(return_value="started")
        self.assertEqual(startup.with_setup_key(wizard, Mock(return_value=config))(), "started")
        config.save.assert_not_called()
        wizard.assert_called_once_with()
