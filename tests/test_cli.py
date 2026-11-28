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
        with patch.object(cli.platform, 'system', return_value='Windows'), \
             patch.object(cli.subprocess, 'CREATE_NEW_CONSOLE', 0, create=True), \
             patch.object(cli.subprocess, 'Popen') as popen:
            self.assertEqual(cli.run_command('echo hello'), 0)

        args, kwargs = popen.call_args
        self.assertEqual(args[0][:5], ['powershell.exe', '-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass'])
        self.assertEqual(args[0][-2:], ['-Command', 'echo hello'])
        self.assertEqual(kwargs['creationflags'], 0)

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


class GroupingTests(unittest.TestCase):
    def test_split_label_no_slash_is_empty_group(self):
        self.assertEqual(cli.split_label('home'), ('', 'home'))

    def test_split_label_first_slash_separates_group(self):
        self.assertEqual(cli.split_label('Tools/grep'), ('Tools', 'grep'))
        self.assertEqual(cli.split_label('Tools/Net/curl'), ('Tools', 'Net/curl'))

    def test_split_label_trailing_slash_is_not_a_group(self):
        self.assertEqual(cli.split_label('Tools/'), ('', 'Tools/'))

    def test_build_menu_rows_inserts_header_only_on_change(self):
        favs = [
            cli.Favorite('command', 'g', 'Tools/grep'),
            cli.Favorite('command', 'a', 'Tools/awk'),
            cli.Favorite('url', 'h', 'home'),
            cli.Favorite('command', 'k', 'Other/key'),
        ]
        rows = cli.build_menu_rows(favs)
        self.assertEqual([(r['kind'], r.get('group', ''), r.get('leaf', '')) for r in rows], [
            ('header', 'Tools', ''),
            ('item', 'Tools', 'grep'),
            ('item', 'Tools', 'awk'),
            ('item', '', 'home'),
            ('header', 'Other', ''),
            ('item', 'Other', 'key'),
        ])


class OpenValueShellModeTests(unittest.TestCase):
    def test_path_directory_in_shell_opens_shell_at_dir(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(cli, 'open_shell', return_value=0) as open_shell:
                self.assertEqual(cli.open_value(tmp, 'path', shell=True), 0)
            open_shell.assert_called_once_with(Path(tmp))

    def test_path_file_in_shell_opens_shell_at_parent(self):
        import tempfile
        from pathlib import Path

        with tempfile.NamedTemporaryFile(suffix='.txt', delete=False) as tf:
            tf.write(b'x')
            file_path = Path(tf.name)
        try:
            with patch.object(cli, 'open_shell', return_value=0) as open_shell:
                self.assertEqual(cli.open_value(str(file_path), 'path', shell=True), 0)
            open_shell.assert_called_once_with(file_path.parent)
        finally:
            file_path.unlink()

    def test_path_default_uses_open_path(self):
        with patch.object(cli, 'open_path') as open_path, patch.object(cli.Path, 'exists', return_value=True):
            self.assertEqual(cli.open_value('C:/somewhere', 'path'), 0)
        open_path.assert_called_once()



class DrainDuplicatesTests(unittest.TestCase):
    def _queue(self, items):
        from queue import Queue
        q = Queue()
        for it in items:
            q.put(it)
        return q

    def _drain_to_list(self, q):
        from queue import Empty
        out = []
        while True:
            try:
                out.append(q.get_nowait())
            except Empty:
                return out

    def test_drains_only_same_command(self):
        q = self._queue(['menu', 'menu', 'menu', 'add-clipboard'])
        self.assertEqual(cli.drain_duplicates(q, 'menu'), 3)
        self.assertEqual(self._drain_to_list(q), ['add-clipboard'])

    def test_stops_at_first_different_command(self):
        # When the head is already a different command, drain returns 0 and
        # the queue's contents are preserved (the different command was popped
        # then re-queued at the tail; on a single-element-different head this
        # rotates the queue once).
        q = self._queue(['add-clipboard', 'menu', 'menu'])
        self.assertEqual(cli.drain_duplicates(q, 'menu'), 0)
        self.assertEqual(sorted(self._drain_to_list(q)), ['add-clipboard', 'menu', 'menu'])

    def test_drains_until_different_then_pushes_back(self):
        q = self._queue(['menu', 'menu', 'add-clipboard', 'menu'])
        self.assertEqual(cli.drain_duplicates(q, 'menu'), 2)
        # add-clipboard is requeued at the tail, the trailing menu stays in place.
        self.assertEqual(self._drain_to_list(q), ['menu', 'add-clipboard'])

    def test_empty_queue_returns_zero(self):
        q = self._queue([])
        self.assertEqual(cli.drain_duplicates(q, 'menu'), 0)


class KeyboardListTests(unittest.TestCase):
    def test_keyboard_block_lists_detected_and_override_entries(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp)
            (config / 'keyboards.txt').write_text(
                '# extra keyboard\nBluetooth KB-01\n',
                encoding='utf-8',
            )
            with patch.object(cli, 'config_dir', return_value=config), \
                 patch.object(cli.platform, 'system', return_value='Linux'), \
                 patch.object(cli, 'detect_keyboard_names', return_value=['AT Translated Set 2 keyboard']):
                block = cli.render_keyboard_block()
        self.assertIn('linux-dev-names-include', block)
        self.assertIn('"AT Translated Set 2 keyboard"', block)
        self.assertIn('"Bluetooth KB-01"', block)

    def test_missing_override_file_uses_detection(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(cli, 'config_dir', return_value=Path(tmp)), \
                 patch.object(cli.platform, 'system', return_value='Linux'), \
                 patch.object(cli, 'detect_keyboard_names', return_value=['AT Translated Set 2 keyboard']):
                self.assertIn('AT Translated', cli.render_keyboard_block())

    def test_materialize_injects_keyboard_block(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / 'template.kbd'
            template.write_text('(defcfg\n  process-unmapped-keys yes\n__WISHINGFN_KEYBOARDS__)\n', encoding='utf-8')
            (root / 'keyboards.txt').write_text('Bluetooth KB-01\n', encoding='utf-8')
            with patch.object(cli, 'config_dir', return_value=root), \
                 patch.object(cli.platform, 'system', return_value='Linux'), \
                 patch.object(cli, 'detect_keyboard_names', return_value=[]):
                target = cli.materialize_runtime_config(template)
            rendered = target.read_text(encoding='utf-8')
        self.assertIn('"Bluetooth KB-01"', rendered)
        self.assertNotIn('__WISHINGFN_KEYBOARDS__', rendered)


class KeyboardDetectionTests(unittest.TestCase):
    @staticmethod
    def _block(name, handlers, key_words):
        return f'N: Name="{name}"\nH: Handlers={handlers}\nB: KEY={" ".join(key_words)}\n'

    def test_picks_real_keyboards_only(self):
        letters = sum(1 << code for code in range(30, 45))
        full = ['0', '0', '0', f'{letters:x}']
        text = '\n\n'.join([
            self._block('AT Translated Set 2 keyboard', 'sysrq kbd leds event2', full),
            self._block('Power Button', 'kbd event0', ['0', '0', '0']),
            self._block('Bluetooth KB-01', 'sysrq kbd leds event20', full),
            self._block('kanata', 'sysrq kbd event17', full),
            self._block('libvirtualhid Keyboard', 'sysrq kbd event11 rfkill', full),
            self._block('steamos-manager', 'kbd event29', ['0', '0', '0']),
            self._block('Touchpad', 'mouse1 event7', full),
            self._block('  Mouse for Windows', 'sysrq kbd event4', full),
        ])
        self.assertEqual(
            cli.keyboard_names_from_proc(text),
            ['AT Translated Set 2 keyboard', 'Bluetooth KB-01'],
        )

    def test_exclude_and_force_include_overrides(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'keyboards.txt').write_text('!Bluetooth KB-01\nUSB Keyboard\n', encoding='utf-8')
            with patch.object(cli, 'config_dir', return_value=Path(tmp)), \
                 patch.object(cli.platform, 'system', return_value='Linux'), \
                 patch.object(cli, 'detect_keyboard_names', return_value=['AT Translated Set 2 keyboard', 'Bluetooth KB-01']):
                self.assertEqual(cli.load_keyboard_names(), ['AT Translated Set 2 keyboard', 'USB Keyboard'])


class KanataListenerTests(unittest.TestCase):
    def test_idle_connection_is_not_reconnected(self):
        import queue
        import socket
        import threading
        import time

        server = socket.socket()
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(('127.0.0.1', 0))
        server.listen(1)
        server.settimeout(0.2)
        port = server.getsockname()[1]
        accepted = []
        stop = threading.Event()

        def serve():
            while not stop.is_set():
                try:
                    connection, _ = server.accept()
                except socket.timeout:
                    continue
                except OSError:
                    return
                accepted.append(connection)
                connection.sendall(b'{}\n')

        threading.Thread(target=serve, daemon=True).start()
        commands = queue.Queue()
        with patch.object(cli, 'KANATA_HOST', '127.0.0.1'), patch.object(cli, 'KANATA_PORT', port):
            cli.start_kanata_message_listener(stop, commands)
            time.sleep(2.2)
        stop.set()
        server.close()
        for connection in accepted:
            connection.close()
        self.assertEqual(len(accepted), 1)


if __name__ == '__main__':
    unittest.main()
