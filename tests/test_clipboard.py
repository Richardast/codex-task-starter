from __future__ import annotations

import subprocess
import unittest
from unittest import mock

from codex_task_starter.clipboard import clipboard_candidates, copy_to_clipboard


class ClipboardTests(unittest.TestCase):
    def test_platform_candidates(self) -> None:
        self.assertEqual(clipboard_candidates(platform_name="darwin"), (("pbcopy",),))
        self.assertEqual(
            clipboard_candidates(platform_name="linux", environ={"WAYLAND_DISPLAY": "wayland-0"})[
                0
            ],
            ("wl-copy",),
        )
        self.assertEqual(clipboard_candidates(platform_name="win32")[0][0], "powershell.exe")
        self.assertEqual(clipboard_candidates(platform_name="linux", environ={})[0][0], "xclip")

    def test_text_is_sent_over_stdin_not_command_arguments(self) -> None:
        prompt = 'hello"; remove-everything; #'
        calls: list[tuple[tuple[str, ...], str]] = []

        def fake_run(
            command: tuple[str, ...], **kwargs: object
        ) -> subprocess.CompletedProcess[str]:
            calls.append((command, str(kwargs["input"])))
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        result = copy_to_clipboard(
            prompt,
            platform_name="darwin",
            which=lambda command: f"/usr/bin/{command}",
            run=fake_run,
        )

        self.assertTrue(result.copied)
        self.assertEqual(calls[0][1], prompt)
        self.assertNotIn(prompt, calls[0][0])

    def test_failed_backends_return_error(self) -> None:
        completed = subprocess.CompletedProcess(("xclip",), 1, stdout="", stderr="no display")
        result = copy_to_clipboard(
            "prompt",
            platform_name="linux",
            environ={},
            which=lambda command: command if command == "xclip" else None,
            run=mock.Mock(return_value=completed),
        )
        self.assertFalse(result.copied)
        self.assertIn("no display", result.error or "")

    def test_no_backend_is_graceful(self) -> None:
        result = copy_to_clipboard(
            "prompt", platform_name="linux", environ={}, which=lambda _command: None
        )
        self.assertFalse(result.copied)
        self.assertIn("No supported", result.error or "")


if __name__ == "__main__":
    unittest.main()
