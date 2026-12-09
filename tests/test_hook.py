"""The Claude Code hook (hooks/menu-signal.py): which Claude event makes the controller vibrate."""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("menu_signal", os.path.join(ROOT, "hooks", "menu-signal.py"))
H = importlib.util.module_from_spec(spec)
spec.loader.exec_module(H)


class HookEvents(unittest.TestCase):
    def test_claude_asks_permission(self):
        self.assertEqual(H.body_for({"hook_event_name": "PermissionRequest"}), {"on": True, "kind": "permission"})

    def test_permission_notification_and_idle_reminder(self):
        for t in ("permission_prompt", "elicitation_dialog", ""):
            self.assertEqual(H.body_for({"hook_event_name": "Notification", "notification_type": t}),
                             {"on": True, "kind": "permission", "via": "notification"})
        self.assertIsNone(H.body_for({"hook_event_name": "Notification", "notification_type": "idle_prompt"}))

    def test_claude_asks_a_question(self):
        self.assertEqual(H.body_for({"hook_event_name": "PreToolUse"}), {"on": True, "kind": "question"})

    def test_claude_finished(self):
        self.assertEqual(H.body_for({"hook_event_name": "Stop"}), {"on": False, "kind": "done"})

    def test_answered_or_new_prompt_closes_the_choice(self):
        for name in ("PostToolUse", "UserPromptSubmit"):
            self.assertEqual(H.body_for({"hook_event_name": name}), {"on": False})

    def test_other_events_do_nothing(self):
        self.assertIsNone(H.body_for({"hook_event_name": "SessionStart"}))
        self.assertIsNone(H.body_for({}))


if __name__ == "__main__":
    unittest.main()
