import unittest
from unittest.mock import patch

import wishingfn.cli as cli


class TargetTextTests(unittest.TestCase):
    def test_empty_clipboard_error_marker_is_empty(self):
        self.assertTrue(cli.is_empty_clipboard_error('CLIPBOARD selection doesn\'t exist or form "STRING" not defined'))

    def test_accepts_selection_when_no_prior_clipboard(self):
        self.assertTrue(cli.should_accept_copied_selection('', 'selected text', False))

    def test_rejects_unchanged_prior_clipboard_as_selection(self):
        self.assertFalse(cli.should_accept_copied_selection('old clipboard', 'old clipboard', True))

    def test_restores_empty_prior_clipboard_when_it_existed(self):
        with patch.object(cli, 'write_clipboard') as write_clipboard:
            cli.restore_clipboard('', True)
        write_clipboard.assert_called_once_with('')

    def test_does_not_restore_when_prior_clipboard_unreadable(self):
        with patch.object(cli, 'write_clipboard') as write_clipboard:
            cli.restore_clipboard('', False)
        write_clipboard.assert_not_called()


class FavoritePersistenceTests(unittest.TestCase):
    def test_save_then_load_roundtrip(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(cli, 'config_dir', return_value=Path(tmp)):
                cli.save_favorites([
                    cli.Favorite(kind='command', value='echo hi', label='Hi'),
                    cli.Favorite(kind='url', value='https://example.com', label='Example'),
                ])
                payload = json.loads((Path(tmp) / 'favorites.json').read_text(encoding='utf-8'))
                self.assertEqual(payload[0], {'kind': 'command', 'value': 'echo hi', 'label': 'Hi'})
                loaded = cli.load_favorites()
                self.assertEqual([(f.kind, f.value, f.label) for f in loaded], [
                    ('command', 'echo hi', 'Hi'),
                    ('url', 'https://example.com', 'Example'),
                ])

    def test_save_clears_to_empty_list(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(cli, 'config_dir', return_value=Path(tmp)):
                cli.save_favorites([cli.Favorite(kind='command', value='x', label='y')])
                cli.save_favorites([])
                self.assertEqual(json.loads((Path(tmp) / 'favorites.json').read_text(encoding='utf-8')), [])


class OpenValueTests(unittest.TestCase):
    def test_url_uses_browser(self):
        with patch('webbrowser.open') as browser_open:
            self.assertEqual(cli.open_value('https://example.com', 'url'), 0)
        browser_open.assert_called_once_with('https://example.com')

    def test_command_uses_run_command(self):
        with patch.object(cli, 'run_command', return_value=0) as run_command:
            self.assertEqual(cli.open_value('echo hello', 'command'), 0)
        run_command.assert_called_once_with('echo hello')


class CommandExecutionTests(unittest.TestCase):
    def test_windows_command_opens_persistent_console(self):
        with patch.object(cli.platform, 'system', return_value='Windows'), patch.object(cli.subprocess, 'Popen') as popen:
            self.assertEqual(cli.run_command('echo hello'), 0)

        args, kwargs = popen.call_args
        self.assertEqual(args[0][:5], ['powershell.exe', '-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass'])
        self.assertEqual(args[0][-2:], ['-Command', 'echo hello'])
        self.assertEqual(kwargs['creationflags'], cli.subprocess.CREATE_NEW_CONSOLE)

    def test_linux_terminal_command_holds_window(self):
        command = cli.terminal_command('/usr/bin/gnome-terminal', 'echo hello')
        self.assertIn('--', command)
        self.assertIn('read _', command[-1])


class KanataMessageTests(unittest.TestCase):
    def test_parse_message_push(self):
        self.assertEqual(cli.parse_kanata_message('{"MessagePush":{"message":"menu"}}'), 'menu')

    def test_parse_message_push_list(self):
        self.assertEqual(cli.parse_kanata_message('{"MessagePush":{"message":["menu"]}}'), 'menu')

    def test_ignores_non_message_payload(self):
        self.assertIsNone(cli.parse_kanata_message('{"Other":{}}'))


if __name__ == '__main__':
    unittest.main()
