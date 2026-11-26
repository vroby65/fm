#!/usr/bin/env python3
"""PTY smoke tests using only the Python standard library."""
from __future__ import annotations

import fcntl
import json
import shutil
import sys
import os
import pathlib
import pty
import signal
import subprocess
import struct
import tempfile
import termios
import time

SCRIPT = str(pathlib.Path(__file__).resolve().parents[1] / "fm")
F1 = b"\x1bOP"
F2 = b"\x1bOQ"
F3 = b"\x1bOR"
F4 = b"\x1bOS"
F5 = b"\x1b[15~"
F6 = b"\x1b[17~"
F7 = b"\x1b[18~"
F8 = b"\x1b[19~"
F10 = b"\x1b[21~"
DOWN = b"\x1b[B"
UP = b"\x1b[A"
END = b"\x1b[F"
BACK = b"\x7f"
RIGHT = b"\x1b[C"
LEFT = b"\x1b[D"
ENTER = b"\r"


# Evita l'avvio di applicazioni personali; mount e gli altri comandi GIO restano reali.
OPENER_STUB = tempfile.TemporaryDirectory(prefix="fm-test-opener-")
_opener = pathlib.Path(OPENER_STUB.name) / "gio"
_opener.write_text(f"#!{sys.executable}\n" + r"""import json, os, sys
if sys.argv[1:2] != ['open']:
    real_gio = REAL_GIO
    if real_gio:
        os.execv(real_gio, [real_gio, *sys.argv[1:]])
    sys.exit(127)
log = os.environ.get('FM_TEST_OPEN_LOG')
if log:
    with open(log, 'a') as stream:
        stream.write(json.dumps(sys.argv[1:]) + '\n')
if os.environ.get('FM_TEST_OPEN_ERROR'):
    print('Nessuna applicazione associata', file=sys.stderr)
    sys.exit(4)
print('OUTPUT DEL LAUNCHER')
""".replace('REAL_GIO', repr(shutil.which('gio'))))
_opener.chmod(0o755)


class Session:
    def __init__(self, cwd: pathlib.Path, cols: int = 96, env: dict[str, str] | None = None):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.environ["TERM"] = "xterm-256color"
            os.environ["LC_ALL"] = "C.UTF-8"
            os.environ.pop("NO_COLOR", None)
            os.environ.pop("ABFM_NO_COLOR", None)
            os.environ.pop("ABFM_ASCII", None)
            if env:
                os.environ.update(env)
            os.environ["PATH"] = OPENER_STUB.name + os.pathsep + os.environ["PATH"]
            os.execl(SCRIPT, SCRIPT, str(cwd))
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 28, cols, 0, 0))
        os.set_blocking(self.fd, False)
        self.output = bytearray()
        self.drain(0.3)

    def drain(self, pause: float = 0.07):
        deadline = time.monotonic() + pause
        while time.monotonic() < deadline:
            try:
                data = os.read(self.fd, 65536)
                if data:
                    self.output.extend(data)
                    deadline = min(deadline + 0.005, time.monotonic() + 0.025)
                else:
                    break
            except BlockingIOError:
                time.sleep(0.005)
            except OSError:
                break

    def key(self, value: bytes):
        os.write(self.fd, value)
        self.drain(0.6 if value == b"\x1b" else 0.07)

    def mouse(self, button: int, x: int, y: int, release: bool = False):
        suffix = 'm' if release else 'M'
        self.key(f"\x1b[<{button};{x};{y}{suffix}".encode())

    def type(self, text: str):
        for ch in text.encode("utf-8"):
            self.key(bytes([ch]))

    def resize(self, cols: int):
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 28, cols, 0, 0))
        os.kill(self.pid, signal.SIGWINCH)
        self.drain(0.2)

    def close(self, key: bytes = F10):
        self.key(key)
        for _ in range(50):
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                os.close(self.fd)
                assert os.waitstatus_to_exitcode(status) == 0, f"Programma terminato con {status}"
                return
            time.sleep(0.02)
        os.kill(self.pid, 15)
        os.waitpid(self.pid, 0)
        os.close(self.fd)
        raise AssertionError("Il file manager non termina")


def fixture(root: pathlib.Path):
    source = root / "src"
    dest = root / "dest"
    source.mkdir()
    dest.mkdir()
    (source / "tree").mkdir()
    (source / "tree" / "deep.txt").write_text("profondo")
    (source / "alpha.txt").write_text("alpha")
    (source / "delete.txt").write_text("cancella")
    (source / "file space.txt").write_text("spazi")
    return source, dest


def test_config_created_and_loaded_on_startup():
    import re

    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        work = root / "work"
        work.mkdir()
        (work / "original").write_text("unchanged")
        env = {"XDG_CONFIG_HOME": "", "HOME": tmp}
        config = root / ".config" / "fm" / "fm.conf"
        session = Session(work, env=env)
        try:
            defaults = config.read_text()
            assert "[theme]\n" in defaults and "[keys]\n" in defaults
            assert "panel=38;5;144;48;5;237\n" in defaults
            assert "rename=F2\n" in defaults and "select=F3 Insert Space\n" in defaults
        finally:
            session.close()

        custom = defaults.replace("panel=38;5;144;48;5;237", "panel=38;5;99;48;5;234")
        custom = custom.replace("rename=F2", "rename=F7 Ctrl+g")
        custom += f"\n[theme]\ncursor=$(touch {root / 'unexpected'})\n"
        config.write_text(custom)
        session = Session(work, cols=120, env=env)
        try:
            assert b"\x1b[38;5;99;48;5;234m" in session.output
            assert b"\x1b[38;5;252;48;5;23m" in session.output
            plain = re.sub(rb"\x1b\[[0-9;]*m", b"", session.output)
            assert b"[F7] Rename" in plain
            session.key(b"?")
            assert b"F7 / Ctrl+g" in session.output
            session.key(b"\x1b")
            start = len(session.output)
            session.key(F2)
            assert b"Rename" not in session.output[start:]
            session.key(F7)
            assert b"Rename" in session.output[start:]
            session.key(b"\x1b")
            start = len(session.output)
            session.mouse(0, 15, 25)
            assert b"Rename" in session.output[start:]
            session.key(b"\x1b")
            session.key(b"\x07")
            session.type("renamed")
            session.key(ENTER)
            assert (work / "renamed").read_text() == "unchanged"
        finally:
            session.close()
        assert config.read_text() == custom
        assert not (root / "unexpected").exists()

        xdg = root / "custom-config"
        xdg_config = xdg / "fm" / "fm.conf"
        xdg_config.parent.mkdir(parents=True)
        xdg_config.write_text("[keys]\nquit=F12\n")
        session = Session(work, cols=30, env={**env, "XDG_CONFIG_HOME": str(xdg)})
        session.close(b"\x1b[24~")
        assert config.read_text() == custom
        assert xdg_config.read_text() == "[keys]\nquit=F12\n"


def test_escape_digit_and_insert_decoding():
    source = pathlib.Path(SCRIPT).read_text()
    decoder = source[source.index("input_key() {"):source.index("# Raw mode input:")]
    for sequence, expected in [(b"\x1b" + str(n).encode(), f"F{n or 10}") for n in range(10)] + [(b"\x1b[2~", "F3")]:
        result = subprocess.run(
            ["bash", "-c", decoder + '\nexec 9<&0; PENDING_CHAR=; input_key; printf "%s" "$KEY"'],
            input=sequence, capture_output=True, check=True,
        )
        assert result.stdout.decode() == expected, (sequence, result.stdout)


def test_selection_keys_advance_and_stop_at_last_entry():
    for key in (F3, b"\x1b[2~", b" ", b"\x1b3"):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "a").write_text("a")
            (root / "b").write_text("b")
            session = Session(root)
            try:
                session.key(key)  # marca a e passa a b
                session.key(key)  # marca l'ultimo senza tornare all'inizio
                session.key(key)  # deseleziona l'ultimo
                session.key(F8)
                session.type("y")
                session.key(ENTER)
                assert not (root / "a").exists()
                assert (root / "b").read_text() == "b"
                session.key(F2)
                session.type("c")
                session.key(ENTER)
                assert (root / "c").read_text() == "b"
                session.key(b"\x1b[H")
                session.key(key)  # .. non selezionabile e non avanza
                session.key(F2)
                assert b"Select an item first." in session.output[-1000:]
            finally:
                session.close()


def test_escape_then_digit_with_typing_delay():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "originale").write_text("intatto")
        session = Session(root)
        try:
            os.write(session.fd, b"\x1b")
            session.drain(0.2)
            session.key(b"2")
            session.type("rinominato")
            session.key(ENTER)
            assert (root / "rinominato").read_text() == "intatto"
            session.key(b"\x1b0")
        finally:
            session.close()


def test_queued_navigation_keeps_following_command_responsive():
    for cols in (96, 120):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for n in range(120):
                (root / f"file{n:03}").write_text(str(n))
            session = Session(root, cols=cols)
            try:
                start = len(session.output)
                session.key(DOWN * 80 + F2)
                session.drain(0.3)
                assert len(session.output) - start < 15000, "Troppi ridisegni durante la raffica"
                session.type("rinominato")
                session.key(ENTER)
                session.drain(0.5)
                assert (root / "rinominato").read_text() == "80"
            finally:
                session.close()


def test_connection_shortcuts_create_open_rename_delete_and_restart():
    for focus_root in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            config = root / "config"
            target = root / "cartella con spazi"
            target.mkdir()
            (target / "intatto.txt").write_text("intatto")
            env = {"XDG_CONFIG_HOME": str(config)}
            session = Session(root, cols=120, env=env)
            try:
                for _ in root.parts:
                    session.key(LEFT)  # super-root a sinistra
                session.key(b"\t")  # cartella evidenziata a destra
                if focus_root:
                    session.key(b"\t")
                session.key(b"\x18s")
                link = config / "fm" / "shortcuts" / (target.name + ".lnk")
                assert link.is_symlink()
                assert link.resolve() == target
                if not focus_root:
                    session.key(b"\t")
                session.key(END)
                session.key(ENTER)
                assert b"intatto.txt" in session.output[-10000:]
            finally:
                session.close()
            session = Session(pathlib.Path('/'), env=env)
            try:
                session.key(LEFT)
                session.key(END)
                session.key(F2)
                session.type("Documenti")
                session.key(ENTER)
                renamed = link.with_name("Documenti")
                assert renamed.is_symlink() and not link.is_symlink()
                session.key(F8)
                session.type("n")
                session.key(ENTER)
                assert renamed.is_symlink()
                session.key(F8)
                session.type("y")
                session.key(ENTER)
                assert not renamed.is_symlink()
                assert (target / "intatto.txt").read_text() == "intatto"
            finally:
                session.close()


def test_connection_shortcuts_existing_broken_and_duplicate():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        source = root / "source"
        target = source / "target"
        target.mkdir(parents=True)
        links = root / "config" / "fm" / "shortcuts"
        links.mkdir(parents=True)
        (target / "intatto").write_text("intatto")
        (links / "target.lnk").symlink_to(target)
        (links / "z-rotto").symlink_to(root / "missing")
        (links / "non-link").write_text("ignorato")
        session = Session(source, cols=120, env={"XDG_CONFIG_HOME": str(root / "config")})
        try:
            for _ in source.parts:
                session.key(LEFT)
            session.key(END)
            session.key(ENTER)
            assert b"Shortcut unavailable" in session.output[-5000:]
            session.key(b"\t")
            session.key(b"\x18s")
            assert b"An item with that name already exists" in session.output[-3000:]
            assert (links / "target.lnk").resolve() == target
            assert not (source / "target.lnk").exists(), "Il link deve nascere nella super-root"
            assert (links / "non-link").read_text() == "ignorato"
        finally:
            session.close()


def test_bookmark_requires_a_source_pane():
    source = pathlib.Path(SCRIPT).read_text()
    helper = source[source.index('create_symlink() {'):source.index('# GVfs connections')]
    for dual, message in ((0, 'two panes'), (1, 'directory')):
        script = helper + f"\ndual_pane={dual}; active_pane=0; cwd=@connections; connections_root=@connections; declare -a entries=(local) pane_dirs=(@connections @connections); file_command() {{ printf 'COMANDO_INATTESO'; }}; reload() {{ :; }}; add_shortcut() {{ printf 'COMANDO_INATTESO'; }}; create_symlink; printf '%s' \"$notice\""
        result = subprocess.run(['bash', '-c', script], capture_output=True, text=True, check=True)
        assert 'COMANDO_INATTESO' not in result.stdout
        assert message in result.stdout


def test_remote_bookmark_uri_reconnects_to_saved_directory():
    source = pathlib.Path(SCRIPT).read_text()
    helper = source[source.index('open_shortcut() {'):source.index('# Three lines per entry:')]
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        link = root / "Lavoro"
        for uri, protocol, address, path in (
            ('sftp://user@host:2222/dir%20con%20spazi/%C3%A8', 'ssh', 'user@host:2222', '/dir con spazi/è'),
            ('ftp://user@host:2121/cartella', 'ftp', 'user@host:2121', '/cartella'),
            ('sftp://user@host/a/../../cartella', 'ssh', 'user@host', '/cartella'),
        ):
            if link.is_symlink(): link.unlink()
            link.symlink_to(uri)
            result = subprocess.run(['bash', '-c', helper + '\ndeclare -A remote_labels=() remote_protocols=() remote_addresses=(); connect_remote() { printf "%s\\0" "$@"; }; open_shortcut "$1"', 'fm-test', str(link)], capture_output=True, check=True)
            assert result.stdout.decode().split('\0')[:-1] == [protocol, address, path]


def test_question_help_scroll_resize_and_return():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "originale.txt").write_text("intatto")
        session = Session(root)
        try:
            session.key(b"?")
            assert b"Help" in session.output[-15000:]
            session.key(END)
            assert b"ABFM_ASCII" in session.output[-15000:]
            session.resize(35)
            session.key(b"\x1b[H")
            assert b"Help" in session.output[-8000:]
            session.key(ENTER)
            session.key(F2)
            session.type("ritrovato.txt")
            session.key(ENTER)
            assert (root / "ritrovato.txt").read_text() == "intatto"
        finally:
            session.close()
        session = Session(pathlib.Path('/'), cols=120, env={"XDG_CONFIG_HOME": str(root / 'config'), "ABFM_ASCII": "1", "ABFM_NO_COLOR": "1"})
        try:
            session.key(LEFT)
            session.key(b"?")
            assert b"Help" in session.output[-15000:]
            session.key(b"\x1b")
            assert b"This PC" in session.output[-10000:]
        finally:
            session.close()


def test_open_document_by_keyboard_and_double_click():
    for action in (ENTER, RIGHT, "mouse"):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            work = root / "work"
            work.mkdir()
            document = work / "- report $(touch INATTESO); ' ü\n.PDF"
            document.write_bytes(b"%PDF-1.4\n")
            log = root / "opened.jsonl"
            session = Session(work, env={"FM_TEST_OPEN_LOG": str(log)})
            try:
                if action == "mouse":
                    session.mouse(0, 10, 5)
                    assert not log.exists(), "Il clic singolo deve solo selezionare"
                    session.mouse(0, 10, 5)
                else:
                    session.key(action)
                session.drain(0.1)
                assert json.loads(log.read_text()) == ["open", str(document)]
                assert b"Open requested:" in session.output[-3000:]
                assert b"OUTPUT DEL LAUNCHER" not in session.output
                assert not (work / "INATTESO").exists()
                assert document.read_bytes() == b"%PDF-1.4\n"
            finally:
                session.close()


def test_open_document_error_and_broken_link():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        work = root / "work"
        work.mkdir()
        document = work / "document.txt"
        document.write_text("intatto")
        (work / "broken").symlink_to(work / "missing")
        log = root / "opened.jsonl"
        session = Session(work, env={"FM_TEST_OPEN_LOG": str(log), "FM_TEST_OPEN_ERROR": "1"})
        try:
            session.key(ENTER)  # link interrotto
            assert not log.exists()
            session.key(DOWN)
            session.key(ENTER)
            assert json.loads(log.read_text()) == ["open", str(document)]
            assert b"Nessuna applicazione associata" in session.output[-3000:]
            assert document.read_text() == "intatto"
        finally:
            session.close()


def test_real_gio_uses_isolated_mime_association():
    gio = shutil.which("gio")
    if not gio:
        return
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        apps = root / "data" / "applications"
        config = root / "config"
        apps.mkdir(parents=True)
        config.mkdir()
        handler = root / "handler.py"
        log = root / "opened.json"
        handler.write_text("import json, pathlib, sys; pathlib.Path(sys.argv[1]).write_text(json.dumps(sys.argv[2:]))")
        (apps / "fm-test-viewer.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=FM test viewer\nTerminal=false\n"
            f"Exec={sys.executable} {handler} {log} %f\nMimeType=application/pdf;\n"
        )
        (config / "mimeapps.list").write_text("[Default Applications]\napplication/pdf=fm-test-viewer.desktop;\n")
        document = root / "documento con spazi.pdf"
        document.write_bytes(b"%PDF-1.4\n")
        subprocess.run([gio, "open", str(document)], env={**os.environ, "XDG_CONFIG_HOME": str(config), "XDG_DATA_HOME": str(root / "data")}, capture_output=True, check=True)
        deadline = time.monotonic() + 3
        while not log.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert json.loads(log.read_text()) == [str(document)]


def test_scrolling_redraws_only_active_list():
    for cols in (96, 120):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for n in range(40):
                (root / f"file{n:03}").write_text(str(n))
            session = Session(root, cols=cols)
            try:
                start = len(session.output)
                session.key(b"\x1b[6~")
                screen = session.output[start:]
                assert b"file020" in screen
                assert b"\x1b[1;" not in screen, "Scorrere non deve ridisegnare le cornici"
                assert b"Size" not in screen
                session.key(F2)
                session.type("scelto")
                session.key(ENTER)
                assert (root / "scelto").read_text() == "20"
            finally:
                session.close()


def test_column_separators_continue_through_empty_rows():
    import re

    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "solo.txt").write_text("un file")
        for cols, ascii_mode in ((96, False), (120, False), (80, True)):
            session = Session(root, cols=cols, env={"ABFM_ASCII": str(int(ascii_mode))})
            try:
                for width in (cols, 121):
                    if width != cols:
                        session.output.clear()
                        session.resize(width)
                        session.key(b"\x1b")
                        session.drain(.15)
                    panes = [(1, width)] if width < 100 else [(1, width // 2), (width // 2 + 1, width - width // 2)]
                    separator = "|" if ascii_mode else "│"
                    for x, pane_width in panes:
                        expected = separator + " " * (pane_width - 30) + separator + " " * 10 + separator + " " * 16 + separator
                        for row in range(6, 24):
                            match = re.search(rb"\x1b\[" + f"{row};{x}H".encode() + rb"([^\r\n]*)", bytes(session.output))
                            assert match, (row, x)
                            text = re.sub(rb"\x1b\[[0-9;]*m", b"", match[1]).decode()
                            assert text == expected, (width, row, text)
            finally:
                session.close()


def test_q_does_not_quit():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        session = Session(root)
        try:
            session.key(b"qQ")
            session.key(F7)
            session.type("ancora-aperto")
            session.key(ENTER)
            assert (root / "ancora-aperto").is_dir()
            session.resize(30)
            session.key(b"qQ")
            session.resize(80)
            session.key(F7)
            session.type("dopo-resize")
            session.key(ENTER)
            assert (root / "dopo-resize").is_dir()
        finally:
            session.close()


def test_f1_mc_menu_context_macros_and_prompt():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        work, config = root / "work", root / "config"
        work.mkdir()
        (config / "mc").mkdir(parents=True)
        name = 'file "$(touch pwned)".txt'
        (work / name).write_text("conserva")
        (config / "mc" / "menu").write_text(r"""shell_patterns=0
+ f \.txt$ & ! t t
a Comando file singolo
    printf '%%s\n' %f > singolo
+ t t
b Comando marcati
    printf '%%s\n' %t > marcati
+ f \.deb$
i Installa pacchetto
    touch installato
p Richiesta nome
    value=%{Nome file}
    printf '%%s\n' "$value" > richiesta
v Visualizza risultato
    %view{ascii} printf 'vista'
""")
        session = Session(work, env={"XDG_CONFIG_HOME": str(config), "PAGER": "cat"})
        try:
            session.key(F1)
            assert b"Comando file singolo" in session.output
            assert b"Comando marcati" not in session.output
            assert b"Installa pacchetto" not in session.output
            session.key(b"a")
            assert (work / "singolo").read_text().strip() == name
            assert not (work / "pwned").exists()
            session.key(ENTER)
            session.key(F1)
            session.key(b"p")
            session.type("nome con spazi")
            session.key(ENTER)
            assert (work / "richiesta").read_text().strip() == "nome con spazi"
            session.key(ENTER)
            session.key(F1)
            start = len(session.output)
            session.key(b"v")
            assert b"vista" in session.output[start:]
            session.key(F1)
            session.key(b"\x1b")
            session.drain(.2)
            assert (work / name).read_text() == "conserva"
        finally:
            session.key(b"\x1b")
            session.close()


def test_f1_mc_menu_tagged_and_opposite_directory():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        work, config = root / "work", root / "config"
        work.mkdir()
        dest = root / "dest"
        dest.mkdir()
        (config / "mc").mkdir(parents=True)
        for name in ("a file.txt", "b.txt"):
            (work / name).write_text("demo")
        (config / "mc" / "menu").write_text(r"""shell_patterns=1
+ t t
s Selezione e percorsi
    printf '%%s\n' %s > scelti
    printf '%%s\n' %d %D > percorsi
u Smarca selezione
    printf '%%s\n' %u > smarcati
""")
        session = Session(work, cols=120, env={"XDG_CONFIG_HOME": str(config)})
        try:
            session.key(F3)
            session.key(F3)
            session.key(b"\t")
            session.key(LEFT)
            session.key(b"\x06")
            session.type("dest")
            session.key(ENTER)
            session.key(ENTER)
            session.key(b"\t")
            session.key(F1)
            session.key(b"s")
            assert (work / "scelti").read_text().splitlines() == ["a file.txt", "b.txt"]
            assert (work / "percorsi").read_text().splitlines() == [str(work), str(dest)]
            session.key(ENTER)
            session.key(F1)
            session.key(b"u")
            assert (work / "smarcati").read_text().splitlines() == ["a file.txt", "b.txt"]
            session.key(ENTER)
        finally:
            session.key(b"\x1b")
            session.close()


def test_f1_menu_mouse_scroll_and_resize():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        work, config = root / "work", root / "config"
        work.mkdir()
        (work / "input.txt").write_text("demo")
        (config / "mc").mkdir(parents=True)
        (config / "mc" / "menu").write_text("".join(
            f"{chr(97+i)} Comando numero {i}\n    printf done > comando-{i}\n" for i in range(26)))
        session = Session(work, env={"XDG_CONFIG_HOME": str(config)})
        try:
            session.mouse(0, 4, 25)  # F1 nella barra
            assert b"Commands menu (MC)" in session.output
            session.key(END)
            assert b"Comando numero 25" in session.output
            session.key(ENTER)
            assert (work / "comando-25").read_text() == "done"
            session.key(ENTER)
            session.key(b"\x1b[11~")  # variante CSI di F1
            session.resize(35)
            session.key(b"\x1b[H")
            session.key(DOWN)
            session.mouse(0, 8, 24)  # Run nella finestra stretta
            assert (work / "comando-1").read_text() == "done"
            session.key(ENTER)
        finally:
            session.key(b"\x1b")
            session.close()


def test_directory_remembers_cursor_after_reentry():
    for cols in (80, 120):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            child = root / "cartella"
            child.mkdir()
            for i in range(30):
                (child / f"file-{i:02}.txt").write_text(str(i))
            session = Session(child, cols=cols)
            try:
                session.key(END)
                session.key(LEFT)
                (child / "000-nuovo.txt").write_text("nuovo")
                session.key(RIGHT)
                session.key(F2)
                session.type("ritrovato.txt")
                session.key(ENTER)
                assert (child / "ritrovato.txt").read_text() == "29"
                assert (child / "file-00.txt").read_text() == "0"
            finally:
                session.close()


def test_directory_remembers_marks_and_drops_missing_files():
    for cols, remove in ((80, False), (120, False), (80, True)):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            child, dest, second = (root / name for name in ("cartella", "dest", "second"))
            for path in (child, dest, second): path.mkdir()
            for name in ("a.txt", "b.txt"): (child / name).write_text(name)
            session = Session(child, cols=cols)
            try:
                session.key(F3)
                session.key(F3)
                session.key(LEFT)
                if remove:
                    (child / "b.txt").unlink()
                    (child / "nuovo.txt").write_text("nuovo")
                session.key(RIGHT)
                if cols >= 100: session.resize(80)
                session.key(F5)
                session.type(str(dest))
                session.key(ENTER)
                assert (dest / "a.txt").read_text() == "a.txt"
                assert (dest / "b.txt").exists() == (not remove)
                assert not (dest / "nuovo.txt").exists()
                # Una copia completata azzera i segni: non devono riapparire dal ricordo.
                session.key(LEFT)
                session.key(RIGHT)
                session.key(F5)
                session.type(str(second))
                session.key(ENTER)
                assert (second / "a.txt").exists()
                assert not (second / "b.txt").exists()
            finally:
                session.close()


def test_directory_memory_is_independent_between_panes():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        child, left_dest, right_dest = (root / name for name in ("cartella", "dest-left", "dest-right"))
        for path in (child, left_dest, right_dest): path.mkdir()
        for name in ("a.txt", "b.txt"): (child / name).write_text(name)
        session = Session(child, cols=120)
        try:
            session.key(F3)  # a a sinistra
            session.key(LEFT)
            session.key(b"\t")
            session.key(DOWN)
            session.key(F3)  # b a destra
            session.key(LEFT)
            session.key(b"\t")
            session.key(RIGHT)
            session.resize(80)
            session.key(F5)
            session.type(str(left_dest))
            session.key(ENTER)
            assert (left_dest / "a.txt").exists()
            assert not (left_dest / "b.txt").exists()
            session.resize(120)
            session.key(b"\t")
            session.key(RIGHT)
            session.resize(80)
            session.key(F5)
            session.type(str(right_dest))
            session.key(ENTER)
            assert (right_dest / "b.txt").exists()
            assert not (right_dest / "a.txt").exists()
        finally:
            session.close()


def test_single_pane_transfer_uses_marked_absolute_source():
    for move in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            source, dest = root / "A", root / "B"
            source.mkdir(); dest.mkdir()
            out = root / "out"
            out.mkdir()
            (source / "a-non-marcato.txt").write_text("altro")
            (source / "scelto.txt").write_text("origine")
            (dest / "altro.txt").write_text("destinazione")
            session = Session(source, cols=80)
            try:
                session.key(END)
                session.key(F3)
                session.key(LEFT)
                session.key(DOWN)
                session.key(RIGHT)
                session.key(F6 if move else F5)
                session.key(ENTER)  # destinazione: cartella corrente B
                assert (dest / "scelto.txt").read_text() == "origine"
                assert (source / "scelto.txt").exists() == (not move)
                assert (dest / "altro.txt").read_text() == "destinazione"
                session.key(LEFT)
                session.key(UP)
                session.key(RIGHT)
                session.key(b"\x1b[H")
                session.key(DOWN)  # a-non-marcato.txt
                session.key(F5)
                session.type(str(out))
                session.key(ENTER)
                assert (out / "a-non-marcato.txt").read_text() == "altro"
                assert not (out / "scelto.txt").exists(), "Marcatura consumata riapparsa"
            finally:
                session.key(b"\x1b")
                session.close()


def test_pending_transfer_does_not_fall_back_when_source_disappears():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        source, dest, out = (root / name for name in ("A", "B", "out"))
        for path in (source, dest, out): path.mkdir()
        file = source / "scelto.txt"
        file.write_text("origine")
        (dest / "altro.txt").write_text("destinazione")
        session = Session(source)
        try:
            session.key(F3)
            session.key(LEFT)
            session.key(DOWN)
            session.key(RIGHT)
            file.unlink()
            session.key(F5)
            session.type(str(out))
            session.key(ENTER)
            assert not list(out.iterdir()), "Copiato il file della destinazione al posto della sorgente"
            assert b"Source unavailable" in session.output
        finally:
            session.close()


def test_connections_menu_above_root_and_local_return():
    with tempfile.TemporaryDirectory() as tmp:
        for cols in (80, 120):
            session = Session(pathlib.Path("/"), cols=cols, env={"XDG_CONFIG_HOME": tmp})
            try:
                session.key(LEFT)
                for label in (b"This PC", b"SSH", b"FTP"):
                    assert label in session.output, label
                start = len(session.output)
                session.key(F2)
                assert b"Current name:" not in session.output[start:]
                session.key(b"\x1b[H")
                session.key(ENTER)
                session.key(b"\x1b[H")
                session.key(ENTER)  # /.. dalla root riapre Connections
                assert b"Connections" in session.output[-12000:]
            finally:
                session.close()

def test_remote_connection_dialog_password_hidden_and_cancel():
    with tempfile.TemporaryDirectory() as tmp:
        config = pathlib.Path(tmp) / "config"
        session = Session(pathlib.Path("/"), env={"XDG_CONFIG_HOME": str(config)})
        try:
            session.key(LEFT)
            session.key(DOWN)
            session.key(ENTER)
            assert b"SSH connection" in session.output
            assert b"keyring" in session.output
            session.type("user@example.invalid")
            session.key(b"\t")
            session.type("password-segreta")
            assert b"password-segreta" not in session.output
            session.key(b"\x1b")
            session.drain(.2)
            assert not (config / "fm" / "last-ssh").exists()
            session.key(DOWN)
            session.key(ENTER)
            assert b"FTP connection" in session.output
            session.key(b"\x1b")
            session.drain(.2)
        finally:
            session.key(b"\x1b")
            session.close()


def saved_connection_fixture(config, protocol="ssh", address="user@example.invalid", label="Server prova"):
    import hashlib

    identifier = hashlib.sha256(f"{protocol}\0{address}".encode()).hexdigest()
    directory = config / "fm" / "connections"
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / identifier
    file.write_text(f"{protocol}\n{address}\n{label}\n")
    file.chmod(0o600)
    return file


def test_saved_connections_rename_delete_and_restart():
    with tempfile.TemporaryDirectory() as tmp:
        config = pathlib.Path(tmp) / "config"
        file = saved_connection_fixture(config)
        session = Session(pathlib.Path("/"), env={"XDG_CONFIG_HOME": str(config)})
        try:
            session.key(LEFT)
            assert b"Server prova" in session.output
            session.key(END)
            session.key(F2)
            session.type("NAS di casa")
            session.key(ENTER)
            assert file.read_text().splitlines() == ["ssh", "user@example.invalid", "NAS di casa"]
        finally:
            session.close()
        session = Session(pathlib.Path("/"), env={"XDG_CONFIG_HOME": str(config)})
        try:
            session.key(LEFT)
            assert b"NAS di casa" in session.output
            session.key(END)
            session.key(F8)
            session.type("n")
            session.key(ENTER)
            assert file.exists()
            session.key(F8)
            session.type("y")
            session.key(ENTER)
            assert not file.exists()
            session.key(b"\x1b[H")
            start = len(session.output)
            session.key(F8)
            assert b"Delete" not in session.output[start:], "Voce This PC eliminabile"
        finally:
            session.close()


def test_saved_connection_opens_prefilled_dialog_without_password():
    for protocol in ("ssh", "ftp"):
        with tempfile.TemporaryDirectory() as tmp:
            config = pathlib.Path(tmp) / "config"
            file = saved_connection_fixture(config, protocol=protocol)
            session = Session(pathlib.Path("/"), env={"XDG_CONFIG_HOME": str(config)})
            try:
                session.key(LEFT)
                session.mouse(0, 10, 7)
                session.mouse(0, 10, 7)
                assert f"{protocol.upper()} connection".encode() in session.output
                assert b"user@example.invalid" in session.output
                session.type("other@example.invalid")  # cambia solo il dialog, poi annulla
                session.key(b"\x1b")
                session.drain(.2)
                assert file.read_text().splitlines()[1] == "user@example.invalid"
            finally:
                session.key(b"\x1b")
                session.close()


def test_saved_connections_import_only_once():
    with tempfile.TemporaryDirectory() as tmp:
        config = pathlib.Path(tmp)
        directory = config / "fm"
        directory.mkdir()
        for protocol in ("ssh", "ftp"):
            (directory / f"last-{protocol}").write_text("user@example.invalid\n")
        session = Session(pathlib.Path("/"), env={"XDG_CONFIG_HOME": str(config)})
        try:
            session.key(LEFT)
            assert len(list((directory / "connections").iterdir())) == 2
            for _ in range(2):
                session.key(END)
                session.key(F8)
                session.type("y")
                session.key(ENTER)
            assert not list((directory / "connections").iterdir())
        finally:
            session.close()
        session = Session(pathlib.Path("/"), env={"XDG_CONFIG_HOME": str(config)})
        try:
            session.key(LEFT)
            assert not list((directory / "connections").iterdir()), "Connections eliminate ricreate"
        finally:
            session.close()


def test_selected_symlink_target_in_status_line():
    for cols in (80, 120):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "target.txt").write_text("target")
            (root / "link.txt").symlink_to("target.txt")
            (root / "broken.txt").symlink_to("missing-target.txt")
            session = Session(root, cols=cols)
            try:
                session.key(b"\x1b[H")
                session.key(DOWN)  # broken.txt
                assert b"Link -> missing-target.txt" in session.output[-5000:]
                start = len(session.output)
                session.key(DOWN)  # link.txt
                assert b"Link -> target.txt" in session.output[start:]
                start = len(session.output)
                session.key(DOWN)  # file normale: ripristina l'aiuto
                assert b"Link ->" not in session.output[start:]
                assert b"ctrl+f" in session.output[start:].lower()
                if cols == 120:
                    session.key(b"\t")
                    session.key(b"\x1b[H")
                    session.key(DOWN)
                    assert b"Link -> missing-target.txt" in session.output[-5000:]
            finally:
                session.close()


def test_copy_multiple():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        s = Session(src)
        s.key(F3)        # tree/ (prima directory)
        # F3 avanza ad alpha.txt
        s.key(F3)
        s.key(F5)
        s.type(str(dst))
        s.key(ENTER)
        s.close()
        assert (dst / "tree" / "deep.txt").read_text() == "profondo"
        assert (dst / "alpha.txt").read_text() == "alpha"
        assert (src / "alpha.txt").exists(), "Copia non deve spostare"


def test_cut_move():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        s = Session(src)
        s.key(DOWN)      # alpha.txt
        s.key(F6)
        s.type(str(dst))
        s.key(ENTER)
        s.close()
        assert not (src / "alpha.txt").exists()
        assert (dst / "alpha.txt").read_text() == "alpha"


def test_mkdir_and_delete():
    with tempfile.TemporaryDirectory() as tmp:
        target = pathlib.Path(tmp)
        s = Session(target)
        s.key(F7)
        s.type("nuova")
        s.key(ENTER)
        assert (target / "nuova").is_dir(), "F7 non ha creato la directory"
        s.key(END)
        s.key(F8)
        s.type("y")
        s.key(ENTER)
        s.close()
        assert not (target / "nuova").exists(), "F8 non ha rimosso la directory"


def test_no_overwrite():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        (dst / "alpha.txt").write_text("preesistente")
        s = Session(src)
        s.key(DOWN)
        s.key(F5)
        s.type(str(dst))
        s.key(ENTER)
        s.close()
        assert (dst / "alpha.txt").read_text() == "preesistente", "File sovrascritto!"


def test_filename_with_spaces():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        s = Session(src)
        s.key(END)       # file space.txt
        s.key(F5)
        s.type(str(dst))
        s.key(ENTER)
        s.close()
        assert (dst / "file space.txt").read_text() == "spazi"


def test_delete_cancelled():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "keep.txt").write_text("intatto")
        s = Session(root)
        s.key(F8)
        s.type("n")
        s.key(ENTER)
        s.close()
        assert (root / "keep.txt").read_text() == "intatto"


def test_no_copy_into_self():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "folder").mkdir()
        s = Session(root)
        s.key(F5)
        s.type("folder")
        s.key(ENTER)
        s.close()
        assert not (root / "folder" / "folder").exists()


def test_mouse_double_click_opens_folder():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "folder").mkdir()
        s = Session(root)
        try:
            assert b"\x1b[?1000h\x1b[?1006h" in s.output, "Mouse non attivato"
            assert "┌".encode() in s.output, "Cornici Unicode mancanti"
            assert b"\x1b[38;5;144;48;5;237m" in s.output, "Palette classica MC mancante"
            s.mouse(0, 10, 5)
            s.mouse(0, 10, 5)
            s.key(F7)
            s.type("mouse-created")
            s.key(ENTER)
            assert (root / "folder" / "mouse-created").is_dir(), "Doppio click non apre"
        finally:
            s.close()


def test_mouse_button_mkdir():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        s = Session(root)
        try:
            s.mouse(0, 40, 25)
            s.type("button-made")
            s.key(ENTER)
            assert (root / "button-made").is_dir(), "F7 via mouse non funziona"
        finally:
            s.close()


def test_mouse_prompt_ignores_click():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        s = Session(root)
        try:
            s.key(F7)
            s.mouse(0, 10, 8)
            s.type("clean-name")
            s.key(ENTER)
            assert (root / "clean-name").is_dir(), "Mouse ha corrotto il prompt"
        finally:
            s.close()


def test_mouse_mark_copy():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        s = Session(src)
        try:
            s.mouse(0, 3, 6)
            s.key(F5)
            s.type(str(dst))
            s.key(ENTER)
            assert (dst / "alpha.txt").read_text() == "alpha", "Selezione mouse non funziona"
        finally:
            s.close()


def test_mouse_compact_bar_and_wheel():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for i in range(30):
            (root / f"d{i:02d}").mkdir()
        s = Session(root, cols=40)
        try:
            s.mouse(0, 21, 25)
            s.type("small-window")
            s.key(ENTER)
            assert (root / "small-window").is_dir(), "F7 non cliccabile su finestra stretta"
            for _ in range(28):
                s.mouse(65, 10, 10)
            assert b"d25" in s.output[-2500:], "Rotella non porta ai file piu' in basso"
        finally:
            s.close()



def test_size_and_modification_columns():
    import re

    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        file = root / ("long-name-" * 8 + ".txt")
        file.write_bytes(b"x" * 12345)
        stamp = 1700000000
        os.utime(file, (stamp, stamp))
        expected_date = time.strftime("%d/%m/%Y %H:%M", time.localtime(stamp))
        for cols in (35, 80, 100, 121):
            s = Session(root, cols=cols)
            try:
                plain = re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]", b"", bytes(s.output)).decode()
                assert "Size" in plain and "Last modified" in plain
                assert f"     12345│{expected_date}" in plain
                assert "UP--DIR" in plain
                for row in plain.split("\r\n"):
                    if "12345│" in row:
                        assert len(row.rstrip("\r")) <= cols, (cols, row)
                s.key(DOWN)
                assert b"12345" in s.output
            finally:
                s.close()


def test_reference_palette_and_highlighting():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "dir").mkdir()
        (root / "regular.txt").write_text("text")
        exe = root / "executable.sh"
        exe.write_text("#!/bin/sh\nexit 0\n")
        exe.chmod(0o755)
        (root / "shortcut").symlink_to("regular.txt")
        (root / "broken").symlink_to("does-not-exist")
        s = Session(root)
        try:
            out = bytes(s.output)
            assert b"\x1b[38;5;144;48;5;237m" in out, "Sfondo grigio scuro e testo giallo mancanti"
            assert b"\x1b[38;5;252;48;5;23m" in out, "Selezione petrolio mancante"
            assert b"\x1b[1;38;5;144;48;5;237m" in out, "Directory gialle mancanti"
            assert b"\x1b[38;5;120;48;5;237m" in out, "Runbili verdi mancanti"
            assert b"\x1b[38;5;117;48;5;237m" in out, "Link ciano mancanti"
            assert b"\x1b[38;5;210;48;5;237m" in out, "Link interrotti rossi mancanti"
            assert b"\x1b[38;5;254;48;5;236m" in out, "Barra nera comandi mancante"
            s.key(F3)
            s.key(UP)  # torna sulla riga marcata dopo l'avanzamento automatico
            assert b"\x1b[1;38;5;228;48;5;23m" in s.output, "Selezione marcata gialla mancante"
        finally:
            s.close()


def test_no_color_fallback():
    with tempfile.TemporaryDirectory() as tmp:
        s = Session(pathlib.Path(tmp), env={"ABFM_NO_COLOR": "1"})
        try:
            assert b"\x1b[38;5;144;48;5;237m" not in s.output
            assert b"\x1b[38;5;252;48;5;23m" not in s.output
            assert b"\x1b[38;5;254;48;5;236m" not in s.output
            assert "┌".encode() in s.output
        finally:
            s.close()


def test_ascii_fallback():
    with tempfile.TemporaryDirectory() as tmp:
        s = Session(pathlib.Path(tmp), env={"ABFM_ASCII": "1"})
        try:
            assert b"+" + b"-" * 94 + b"+" in s.output
            assert "┌".encode() not in s.output
        finally:
            s.close()


def test_ascii_no_color_cursor():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "alpha").touch()
        (root / "beta").touch()
        session = Session(root, env={"ABFM_ASCII": "1", "ABFM_NO_COLOR": "1"})
        try:
            assert b"\x1b[5;1H|>   alpha" in session.output
            start = len(session.output)
            session.key(F3)
            assert b"\x1b[5;1H| *  alpha" in session.output[start:]
            assert b"\x1b[6;1H|>   beta" in session.output[start:]
            session.key(UP)
            assert b"\x1b[5;1H|>*  alpha" in session.output[start:]
            session.resize(120)
            start = len(session.output)
            session.key(b"\t")
            assert b"\x1b[5;1H| *  alpha" in session.output[start:]
            assert b"\x1b[5;61H|>   alpha" in session.output[start:]
        finally:
            session.close()


def test_hidden_and_mc_directory_prefix():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "folder").mkdir()
        (root / ".hiddenfile").write_text("secret")
        (root / ".hiddendir").mkdir()
        session = Session(root)
        try:
            screen = bytes(session.output)
            assert b"/.hiddendir" in screen, "Directory nascosta non visibile o senza prefisso /"
            assert b"/folder" in screen, "Le directory devono iniziare con /"
            assert b".hiddenfile" in screen, "File nascosti non visibili di default"
            assert b"folder/" not in screen, "La barra delle directory e' dalla parte sbagliata"
        finally:
            session.close()


def test_mouse_exact_columns_and_rows():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        session = Session(src)
        try:
            # Y=6 corrisponde ad alpha.txt, dopo ../ e tree.
            # X=4 e' il prefisso, non il marcatore * (solo X=3).
            session.mouse(0, 4, 6)
            session.mouse(0, 1, 5)  # bordo: non deve cambiare riga
            session.key(F5)
            session.type(str(dst))
            session.key(ENTER)
            assert (dst / "alpha.txt").is_file(), "Hitbox mouse sfalsata"
            assert not (dst / "tree").exists(), "Click sul bordo ha cambiato riga"
        finally:
            session.close()


def test_no_flicker_on_cursor_navigation():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for n in range(6):
            (root / f"f{n}.txt").write_text("v")
        session = Session(root)
        try:
            initial = bytes(session.output)
            assert initial.count(b"\x1b[2J") == 0, "Clear-screen iniziale superfluo"
            assert initial.endswith(b"\x1b[0m"), "CRLF all'ultima riga del terminale"
            length = len(session.output)
            session.key(DOWN)
            fresh = bytes(session.output[length:])
            assert b"\x1b[2J" not in fresh, "Sfarfallio: clear-screen a ogni tasto"
            assert "┌".encode() not in fresh, "Ridisegno completo ad ogni movimento"
            assert len(fresh) < 900, "Ridisegno troppo esteso per un solo movimento"
        finally:
            session.close()




def test_lynx_arrows_enter_and_back():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "a_directory").mkdir()
        (root / "a_directory" / "inside.txt").write_text("ok")
        (root / "b_directory").mkdir()
        session = Session(root)
        try:
            session.key(RIGHT)
            assert b"inside.txt" in session.output, "Destra non apre la directory"
            session.key(LEFT)
            assert b"/b_directory" in session.output, "Sinistra non torna al padre"
            session.key(DOWN)
            session.key(RIGHT)
            assert b"/b_directory" in session.output
            session.key(LEFT)
            assert b"/a_directory" in session.output
        finally:
            session.close()


def test_millis_italian_decimal_comma():
    source = pathlib.Path(SCRIPT).read_text()
    start = source.index("now_millis() {\n")
    end = source.index("\nreload() {", start)
    func = source[start:end]
    for stamp, expected in (("1793001314,090467", "1793001314090"),
                            ("1793001314.090467", "1793001314090"),
                            ("1793001314,009467", "1793001314009")):
        shell = "unset EPOCHREALTIME; EPOCHREALTIME='" + stamp + "'\n" + func + "\nnow_millis\n"
        result = subprocess.run(["bash", "-c", shell], capture_output=True, text=True, check=True)
        assert result.stdout.strip() == expected, (stamp, result.stdout, result.stderr)
        assert not result.stderr


def test_repeated_clicks_no_crash():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "afile.txt").write_text("test")
        (root / "adir").mkdir()
        session = Session(root)
        try:
            for _ in range(10):
                session.mouse(0, 10, 6)
            session.key(LEFT)
            assert b"valore troppo grande" not in session.output
            assert b"value too great" not in session.output
        finally:
            session.close()



def test_execute_interactive_script():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        runner = root / "run me.sh"
        marker = root / "result.txt"
        runner.write_text("#!/bin/sh\nprintf 'Type a word: '\nread value\nprintf '%s' \"$value\" > result.txt\n")
        runner.chmod(0o755)
        session = Session(root)
        try:
            session.key(ENTER)
            assert b"Type a word:" in session.output, "Non avvia lo script"
            session.type("working")
            session.key(ENTER)
            session.key(ENTER)  # conferma ritorno al TUI
            assert marker.read_text() == "working", "stdin del processo non interattivo"
            assert b"exit code 0" in session.output, "Terminale non ripristinato"
        finally:
            session.close()


def test_attributes_sudo_retry_and_cancel():
    for command, cancel, denied in (("chmod", False, True), ("chown", False, True),
                                     ("chmod", True, True), ("chmod", "interrupt", True),
                                     ("chown", False, False)):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            work = root / "work"
            work.mkdir()
            file = work / "owned.txt"
            file.write_text("conserva")
            file.chmod(0o644)
            tools = root / "bin"
            tools.mkdir()
            error = "Operation not permitted" if denied else "invalid user"
            mock = tools / command
            mock.write_text(f"#!/bin/sh\nprintf '%s\\n' '{command}: {error}' >&2\nexit 1\n")
            mock.chmod(0o755)
            log = root / "sudo.log"
            sudo = tools / "sudo"
            sudo.write_text("""#!/bin/sh
printf '%s\n' "$*" >> "$FM_TEST_SUDO_LOG"
printf 'Password sudo: ' > /dev/tty
stty -echo < /dev/tty
IFS= read -r answer < /dev/tty
stty echo < /dev/tty
printf '\n' > /dev/tty
[ "$FM_TEST_SUDO_CANCEL" = 1 ] && exit 1
shift
command=$1
shift
exec "/usr/bin/$command" "$@"
""")
            sudo.chmod(0o755)
            session = Session(work, env={"PATH": f"{tools}:{os.environ['PATH']}",
                                        "FM_TEST_SUDO_LOG": str(log),
                                        "FM_TEST_SUDO_CANCEL": str(int(bool(cancel)))})
            try:
                session.key(b"\x18c")
                if command == "chmod":
                    session.type("600")
                else:
                    session.key(b"\t")
                    session.type(f"{os.getuid()}:{os.getgid()}")
                session.key(ENTER)
                if denied:
                    assert b"Password sudo:" in session.output
                    session.key(b"\x03" if cancel == "interrupt" else b"password-di-prova\n")
                    session.drain(0.2)
                    assert "-- " + command + " -- " in log.read_text()
                    assert b"password-di-prova" not in session.output, "Password mostrata a schermo"
                    assert ("Failed: 1" if cancel else "Failed: 0").encode() in session.output
                    if command == "chmod":
                        assert file.stat().st_mode & 0o777 == (0o644 if cancel else 0o600)
                else:
                    assert not log.exists(), "sudo usato per un errore diverso dai permessi"
                    assert b"invalid user" in session.output
                assert file.read_text() == "conserva"
                session.key(b"\x18c")
                assert b"Permissions and owner" in session.output[-15000:]
                session.key(b"\x1b")
                session.drain(0.2)
            finally:
                session.key(b"\x1b")
                session.close()


def test_ctrl_x_unified_dialog():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        file = root / "mode.txt"
        file.write_text("data")
        file.chmod(0o644)
        session = Session(root)
        try:
            session.key(b"\x18")
            assert b"Permissions and owner" not in session.output
            session.key(b"c")
            assert b"Permissions and owner" in session.output
            assert b"Users" in session.output and b"Groups" in session.output
            session.type("600")
            session.key(b"\t")
            session.type(f"{os.getuid()}:{os.getgid()}")
            session.key(ENTER)
            assert file.stat().st_mode & 0o777 == 0o600
            assert f"chown {os.getuid()}:{os.getgid()}: changed 1".encode() in session.output
            assert b"chmod 600: changed 1" in session.output
            session.key(b"\x18o")
            assert b"Ctrl+X: C for attributes" in session.output
        finally:
            session.key(b"\x1b")
            session.close()


def test_ctrl_x_chmod():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        f = root / "plain.sh"
        f.write_text("#!/bin/sh\nexit 0\n")
        f.chmod(0o644)
        session = Session(root)
        try:
            session.key(b"\x18c")
            session.type("755")
            session.key(ENTER)
            assert f.stat().st_mode & 0o777 == 0o755, "chmod non applicato"
            session.key(b"\x18c")
            session.type("999")
            session.key(ENTER)
            assert f.stat().st_mode & 0o777 == 0o755, "chmod invalido applicato"
        finally:
            session.close()


def test_ctrl_s_symlink():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "origin.txt").write_text("source")
        session = Session(root)
        try:
            session.key(b"\x18s")
            target = root / "origin.txt.lnk"
            assert target.is_symlink(), "link simbolico non creato"
            assert os.readlink(target) == str(root / "origin.txt"), "link deve essere assoluto"
            assert target.read_text() == "source"
            # Spostando il link, il target assoluto deve restare risolvibile.
            relocated_dir = root / "dest"
            relocated_dir.mkdir()
            relocated = relocated_dir / "moved-link.txt"
            relocated.symlink_to(os.readlink(target))
            assert relocated.read_text() == "source", "link assoluto rotto dopo spostamento"
            session.key(b"\x13")
            assert target.is_symlink(), "link esistente sovrascritto"
        finally:
            session.close()


def test_ctrl_x_chown_nonprivileged():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        file = root / "owned.txt"
        file.write_text("owned")
        session = Session(root)
        try:
            session.key(b"\x18c\t")
            session.type(f"{os.getuid()}:{os.getgid()}")
            session.key(ENTER)
            assert file.is_file(), "chown ha modificato il contenuto"
            assert file.stat().st_uid == os.getuid()
            assert b"chown " in session.output, "Non e' stato eseguito chown"
        finally:
            session.close()




def test_f10_quits_and_restores_terminal():
    with tempfile.TemporaryDirectory() as tmp:
        session = Session(pathlib.Path(tmp))
        session.key(F10)
        for _ in range(60):
            pid, status = os.waitpid(session.pid, os.WNOHANG)
            if pid:
                assert os.waitstatus_to_exitcode(status) == 0
                assert b"\x1b[?1000l\x1b[?1006l" in session.output
                os.close(session.fd)
                break
            time.sleep(0.02)
        else:
            os.kill(session.pid, 15)
            os.waitpid(session.pid, 0)
            os.close(session.fd)
            raise AssertionError("F10 non ha terminato il programma")


def test_chmod_dialog_toggle_and_cancel():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        f = root / "mode.txt"
        f.write_text("data")
        f.chmod(0o644)
        session = Session(root)
        try:
            session.key(b"\x18c")
            assert b"Permissions and owner" in session.output
            session.key(DOWN)   # gruppo / lettura
            session.key(RIGHT)  # gruppo / scrittura
            session.key(b" ")   # attiva il permesso scrittura al gruppo
            session.key(ENTER)
            assert f.stat().st_mode & 0o777 == 0o664
            session.key(b"\x18c")
            session.type("777")
            session.key(b"\x1b")
            assert f.stat().st_mode & 0o777 == 0o664, "Esc non annulla"
        finally:
            session.close()


def test_chown_dialog_group_tab_navigation():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        f = root / "owned.txt"
        f.write_text("data")
        session = Session(root)
        try:
            session.key(b"\x18c\t")
            assert b"Permissions and owner" in session.output
            session.type(str(os.getuid()))
            session.key(b"\t")
            session.type(str(os.getgid()))
            session.key(ENTER)
            assert f.stat().st_uid == os.getuid()
            assert f.stat().st_gid == os.getgid()
            assert f"chown {os.getuid()}:{os.getgid()}: changed 1".encode() in session.output
        finally:
            session.close()




def test_permission_dialog_mouse_buttons_and_resize():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        file = root / "mode.txt"
        file.write_text("data")
        file.chmod(0o644)
        session = Session(root)
        try:
            session.key(b"\x18c")
            session.mouse(0, 30, 8)  # scrittura gruppo
            session.mouse(0, 38, 24)  # Apply
            assert file.stat().st_mode & 0o777 == 0o664
            session.key(b"\x18c")
            session.type("777")
            session.key(b"\t\t\t\t")  # Cancel
            session.key(ENTER)
            assert file.stat().st_mode & 0o777 == 0o664
            session.key(b"\x18c\t")
            session.type(f"{os.getuid()}:{os.getgid()}")
            session.mouse(0, 38, 24)
            assert f"chown {os.getuid()}:{os.getgid()}: changed 1".encode() in session.output
            session.key(b"\x18c")
            session.resize(35)
            session.key(b"\t")
            assert b"Groups" in session.output[-6000:]
            session.key(b"\x1b")
            session.drain(0.2)
            assert b"Attribute changes" in session.output
        finally:
            session.key(b"\x1b")
            session.close()



def test_chown_mc_lists_and_cancel():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        file = root / "owned.txt"
        file.write_text("data")
        session = Session(root)
        try:
            session.key(b"\x18c\t")
            for label in (b"Users", b"Groups", b"File", b"Apply", b"Cancel"):
                assert label in session.output[-12000:], label
            session.key(DOWN)
            session.key(b"\t")
            session.key(DOWN)
            session.key(b"\t")
            session.key(b"\t")  # Cancel
            session.key(ENTER)
            assert b"Attribute changes cancelled" in session.output
            assert file.stat().st_uid == os.getuid()
            session.key(b"\x18c\t")
            session.type(f"{os.getuid()}:{os.getgid()}")
            session.key(ENTER)
            assert f"chown {os.getuid()}:{os.getgid()}: changed 1".encode() in session.output
            session.key(b"\x18c\t")
            session.key(UP)
            session.key(DOWN)
            session.key(b"\t")
            session.key(UP)
            session.key(DOWN)
            session.key(ENTER)
            import pwd
            import grp
            spec = f"{pwd.getpwuid(os.getuid()).pw_name}:{grp.getgrgid(os.getgid()).gr_name}"
            assert f"chown {spec}: changed 1".encode() in session.output
        finally:
            session.close()


def test_file_operations_retry_with_sudo():
    for operation, command in (("rename", "mv"), ("copy", "cp"), ("move", "mv"),
                               ("mkdir", "mkdir"), ("delete", "rm"), ("link", "ln")):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            work, dest, tools = (root / name for name in ("work", "dest", "bin"))
            for path in (work, dest, tools):
                path.mkdir()
            source = work / "originale.txt"
            source.write_text("conserva")
            mock = tools / command
            mock.write_text("#!/bin/sh\nprintf 'Permission denied\\n' >&2\nexit 1\n")
            mock.chmod(0o755)
            log = root / "sudo.log"
            sudo = tools / "sudo"
            sudo.write_text("""#!/bin/sh
printf '%s\n' "$*" >> "$FM_TEST_SUDO_LOG"
printf 'Password sudo: ' > /dev/tty
stty -echo < /dev/tty
IFS= read -r answer < /dev/tty
stty echo < /dev/tty
printf '\n' > /dev/tty
shift
command=$1
shift
exec "/usr/bin/$command" "$@"
""")
            sudo.chmod(0o755)
            session = Session(work, env={"PATH": f"{tools}:{os.environ['PATH']}", "FM_TEST_SUDO_LOG": str(log)})
            try:
                if operation == "rename":
                    session.key(F2)
                    session.type("rinominato.txt")
                    session.key(ENTER)
                elif operation in ("copy", "move"):
                    session.key(F5 if operation == "copy" else F6)
                    session.type(str(dest))
                    session.key(ENTER)
                elif operation == "mkdir":
                    session.key(F7)
                    session.type("nuova")
                    session.key(ENTER)
                elif operation == "delete":
                    session.key(F8)
                    assert not log.exists(), "sudo prima della conferma di eliminazione"
                    session.type("y")
                    session.key(ENTER)
                else:
                    session.key(b"\x18s")
                assert b"Password sudo:" in session.output, operation
                session.key(b"password-di-prova\n")
                session.drain(.15)
                assert log.read_text().startswith(f"-- {command} ")
                assert b"password-di-prova" not in session.output
                if operation == "rename": assert (work / "rinominato.txt").read_text() == "conserva"
                elif operation in ("copy", "move"):
                    assert (dest / source.name).read_text() == "conserva"
                    assert source.exists() == (operation == "copy")
                elif operation == "mkdir": assert (work / "nuova").is_dir()
                elif operation == "delete": assert not source.exists()
                else: assert (work / "originale.txt.lnk").is_symlink()
            finally:
                session.key(b"\x1b")
                session.close()


def test_rename_dialog_edit_cancel_and_mouse():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        file = root / "originale.txt"
        file.write_text("conserva")
        session = Session(root)
        try:
            session.key(F2)
            assert b"Current name:" in session.output and b"New name:" in session.output
            session.type("annullato.txt")
            session.key(b"\t\t")
            session.key(ENTER)
            assert file.read_text() == "conserva"
            assert not (root / "annullato.txt").exists()
            session.key(F2)
            session.key(END)
            session.key(BACK)
            session.type("T")
            session.key(ENTER)
            edited = root / "originale.txT"
            assert edited.read_text() == "conserva"
            session.key(F2)
            session.type("rinominato.txt")
            session.mouse(0, 39, 18)  # pulsante Rename
            assert (root / "rinominato.txt").read_text() == "conserva"
        finally:
            session.key(b"\x1b")
            session.close()


def test_f2_rename_and_no_overwrite():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "a.txt").write_text("originale")
        (root / "b.txt").write_text("esistente")
        session = Session(root)
        try:
            session.key(F2)
            session.type("b.txt")
            session.key(ENTER)
            assert (root / "a.txt").read_text() == "originale"
            assert (root / "b.txt").read_text() == "esistente"
            session.key(F2)
            session.type("nuovo nome.txt")
            session.key(ENTER)
            assert not (root / "a.txt").exists()
            assert (root / "nuovo nome.txt").read_text() == "originale"
        finally:
            session.close()


def test_f4_editor_interactive():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        target = root / "a file.txt"
        target.write_text("prima")
        editor = root / "editor"
        editor.write_text('#!/bin/sh\nprintf "Editor: "\nread value\nprintf "%s" "$value" > "$1"\n')
        editor.chmod(0o755)
        session = Session(root, env={"EDITOR": str(editor)})
        try:
            session.key(F4)
            assert b"Editor:" in session.output
            session.type("modificato")
            session.key(ENTER)
            assert target.read_text() == "modificato"
            session.key(F7)
            session.type("dopo-editor")
            session.key(ENTER)
            assert (root / "dopo-editor").is_dir()
        finally:
            session.close()


def test_f4_bundled_fmedit_save_and_return():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        work = root / "work"
        work.mkdir()
        target = work / "a file.txt"
        target.write_text("before")
        editor = pathlib.Path(SCRIPT).with_name("fmedit")
        config_dir = root / "config"
        config = config_dir / "fm" / "fm.conf"
        config.parent.mkdir(parents=True)
        config.write_text("[theme]\ntitle=33;45\n")
        session = Session(work, env={"EDITOR": str(editor), "XDG_CONFIG_HOME": str(config_dir)})
        try:
            start = len(session.output)
            session.key(F4)
            assert b"\x1b[0;33;45m fmedit" in session.output[start:]
            session.key(b"\x01")  # Select all in the real bundled editor.
            session.type("after")
            session.key(F10)  # Save and return to fm.
            assert target.read_text() == "after"
            session.key(F7)
            session.type("after-editor")
            session.key(ENTER)
            assert (work / "after-editor").is_dir()
        finally:
            session.close()


def test_move_no_overwrite_and_cancel():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        (dst / "alpha.txt").write_text("esistente")
        session = Session(src)
        try:
            session.key(DOWN)
            session.key(F6)
            session.type(str(dst))
            session.key(ENTER)
            assert (src / "alpha.txt").read_text() == "alpha"
            assert (dst / "alpha.txt").read_text() == "esistente"
            session.key(F5)
            session.key(b"\x1b")
            session.drain(0.15)
            assert not (dst / "tree").exists()
        finally:
            session.close()



def test_editor_fallback_and_arguments():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        commands = root / "commands"
        commands.mkdir()
        nano = commands / "nano"
        nano.write_text('#!/bin/sh\nif [ "$1" = "-w" ]; then shift; fi\nprintf "editato" > "$1"\n')
        nano.chmod(0o755)
        target = root / "a.txt"
        for editor in ("", str(nano) + " -w"):
            target.write_text("prima")
            session = Session(root, env={"EDITOR": editor, "PATH": str(commands) + os.pathsep + os.environ["PATH"]})
            try:
                session.key(DOWN)  # salta la directory commands
                session.key(F4)
                assert target.read_text() == "editato"
            finally:
                session.close()


def test_mouse_rename_directory_wide_bar():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "prima").mkdir()
        (root / "prima" / "file").write_text("intatto")
        session = Session(root, cols=120)
        try:
            session.mouse(0, 15, 25)  # F2 nella barra estesa
            session.type("dopo")
            session.key(ENTER)
            assert not (root / "prima").exists()
            assert (root / "dopo" / "file").read_text() == "intatto"
        finally:
            session.close()


def test_move_multiple_relative_destination():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        session = Session(src)
        try:
            session.key(F3)  # tree, poi avanza ad alpha.txt
            session.key(F3)  # alpha.txt
            session.key(F6)
            session.type("../dest")
            session.key(ENTER)
            assert (dst / "tree" / "deep.txt").read_text() == "profondo"
            assert (dst / "alpha.txt").read_text() == "alpha"
            assert not (src / "tree").exists()
            assert not (src / "alpha.txt").exists()
        finally:
            session.close()



def test_filter_dialog_content_and_actions():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        nested = root / "cartella con spazi"
        nested.mkdir()
        (root / "Report.TXT").write_text("Una frase SPECIALE [x] qui")
        (root / "report-altro.txt").write_text("altro")
        (root / "report.bin").write_bytes(b"\0speciale [x]")
        (root / "altro.txt").write_text("speciale [x]")
        (nested / "Report-nascosto.txt").write_text("speciale [x]")
        (root / "Report-link.txt").symlink_to(nested / "Report-nascosto.txt")
        log = root / "opened.jsonl"
        session = Session(root, env={"FM_TEST_OPEN_LOG": str(log)})
        try:
            session.key(b"\x06")
            assert b"File name:" in session.output and b"Content text:" in session.output
            session.type("report")
            session.key(b"\t")
            session.type("speciale [x]")
            start = len(session.output)
            session.key(ENTER)
            screen = session.output[start:]
            assert b"Report.TXT" in screen
            assert b"report-altro.txt" not in screen
            assert b"report.bin" not in screen
            assert b"Report-nascosto.txt" not in screen
            assert b"Report-link.txt" not in screen
            session.key(ENTER)
            assert json.loads(log.read_text().splitlines()[0]) == ["open", str(root / "Report.TXT")]
            session.key(F2)
            session.type("rinominato.txt")
            session.key(ENTER)
            assert (root / "rinominato.txt").is_file()
            assert not (nested / "rinominato.txt").exists()
        finally:
            session.close()


def test_filter_dialog_cancel_resize_and_content_only():
    for cols in (35, 96, 120):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "deep").mkdir()
            (root / "deep" / "escluso.txt").write_text("ago nel testo")
            (root / "a.txt").write_text("ago nel testo")
            (root / "b.txt").write_text("altro")
            session = Session(root, cols=cols)
            try:
                session.key(b"\x06")
                session.key(b"\t")
                session.type("AGO")
                session.key(ENTER)
                assert b"Results: 1." in session.output[-10000:]
                assert b"escluso.txt" not in session.output[-10000:]
                session.key(b"\x06")
                session.key(b"\x15")
                session.type("inesistente")
                session.resize(60)
                session.key(b"\x1b")
                start = len(session.output)
                session.key(b"r")
                assert b"a.txt" in session.output[start:]
                session.key(b"\x1b")
                session.key(b"\x06")
                session.type("nessun-file")
                session.key(ENTER)
                session.key(ENTER)
                assert b"No matches" in session.output[-3000:]
                session.key(b"\x1b")
            finally:
                session.close()


def test_content_filter_panes_cache_and_refresh():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        work = root / "work"
        work.mkdir()
        (work / "a.txt").write_text("alpha")
        (work / "b.txt").write_text("beta")
        tools = root / "bin"
        tools.mkdir()
        log = root / "grep.log"
        grep = tools / "grep"
        grep.write_text('#!/bin/sh\nprintf "scan\\n" >> "$FM_TEST_GREP_LOG"\nexec /usr/bin/grep "$@"\n')
        grep.chmod(0o755)
        session = Session(work, cols=120, env={"PATH": str(tools) + os.pathsep + os.environ["PATH"], "FM_TEST_GREP_LOG": str(log)})
        try:
            for query in ("alpha", "beta"):
                session.key(b"\x06")
                session.key(b"\t")
                session.type(query)
                session.key(ENTER)
                session.key(b"\t")
            assert len(log.read_text().splitlines()) == 4
            session.resize(96)
            session.resize(120)
            session.key(b"\t")
            session.key(b"\t")
            assert len(log.read_text().splitlines()) == 4, "Contenuto riletto durante il ridisegno"
            session.key(b"r")
            assert len(log.read_text().splitlines()) == 6
            session.key(F2)
            session.type("left.txt")
            session.key(ENTER)
            assert (work / "left.txt").read_text() == "alpha"
            session.key(b"\t")
            session.key(F2)
            session.type("right.txt")
            session.key(ENTER)
            assert (work / "right.txt").read_text() == "beta"
            session.key(b"\x06")
            session.key(b"\t")
            session.type("alpha")
            session.key(ENTER)
            session.key(b"\t")
            session.key(F2)
            session.type("updated.txt")
            session.key(ENTER)
            session.key(b"\t")
            session.key(F2)
            session.type("final.txt")
            session.key(ENTER)
            assert (work / "final.txt").read_text() == "alpha", "Risultati opposti non aggiornati dopo la rinomina"
        finally:
            session.close()


def test_filter_dialog_mouse_buttons_and_editing():
    for cols in (35, 96, 120):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "a.txt").write_text("frase esatta")
            (root / "b.txt").write_text("altro")
            session = Session(root, cols=cols)
            try:
                session.key(b"\x06")
                session.type("aX.txt")
                session.key(b"\x1b[H")
                session.key(RIGHT)
                session.key(b"\x1b[3~")
                width = min(cols - 4, 72)
                x = (cols - width) // 2 + 1
                y = (28 - 12) // 2 + 1
                session.mouse(0, x + 4, y + 5)
                session.type("frase esattx")
                session.key(LEFT)
                session.key(b"\x1b[3~")
                session.type("a")
                session.mouse(0, x + (width - 25) // 2 + 2, y + 9)
                session.key(F2)
                session.type("scelto.txt")
                session.key(ENTER)
                assert (root / "scelto.txt").read_text() == "frase esatta"
                assert (root / "b.txt").is_file()
                session.key(b"\x06")
                session.type("non-applicare")
                session.mouse(0, x + (width - 25) // 2 + 17, y + 9)
                session.key(F2)
                session.type("ancora.txt")
                session.key(ENTER)
                assert (root / "ancora.txt").is_file()
            finally:
                session.close()


def test_filter_dialog_and_enter_opens_or_runs():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "altro").mkdir()
        (root / "cartella").mkdir()
        (root / "cartella" / "inside.txt").write_text("dentro")
        runner = root / "esegui.sh"
        runner.write_text('#!/bin/sh\nprintf eseguito > risultato\n')
        runner.chmod(0o755)
        session = Session(root)
        try:
            session.key(b"\x06")
            start = len(session.output)
            session.type("car")
            session.key(ENTER)
            screen = session.output[start:]
            assert b"/cartella" in screen
            assert b"/altro" not in screen, "Filtro non applicato"
            session.key(ENTER)
            session.key(F7)
            session.type("nuova")
            session.key(ENTER)
            assert (root / "cartella" / "nuova").is_dir()
            session.key(BACK)
            session.key(b"\x06")
            session.type("esegui")
            session.key(ENTER)
            session.key(ENTER)
            assert (root / "risultato").read_text() == "eseguito"
            session.key(ENTER)  # ritorna dall'eseguibile
            session.key(b"\x06")
            session.type("inesistente")
            session.key(ENTER)
            session.key(ENTER)
            assert b"No matches" in session.output
            session.key(b"\x1b")
            session.drain(.2)
        finally:
            session.key(b"\x1b")
            session.close()


def test_parent_reselects_departed_directory():
    for cols in (80, 120):
        for back in (LEFT, BACK, b"parent-row"):
            with tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                for i in range(30):
                    (root / f"dir-{i:02}").mkdir()
                session = Session(root, cols=cols)
                try:
                    session.key(END)
                    session.key(ENTER)
                    if back == b"parent-row":
                        session.key(b"\x1b[H")
                        session.key(ENTER)
                    else:
                        session.key(back)
                    session.key(F2)
                    session.type("ritrovata")
                    session.key(ENTER)
                    assert not (root / "dir-29").exists()
                    assert (root / "ritrovata").is_dir()
                finally:
                    session.close()


def test_filter_dialog_spaces_backspace_and_escape():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for name in ("alfa uno.txt", "alfa due.txt", "beta.txt"):
            (root / name).write_text(name)
        session = Session(root)
        try:
            session.key(b"\x06")
            session.type("alfa ux")
            session.key(BACK)
            start = len(session.output)
            session.key(ENTER)
            assert b"alfa uno.txt" in session.output[start:]
            assert b"alfa due.txt" not in session.output[start:]
            session.key(b"\x06")
            session.key(b"\x15")
            session.type("beta")
            session.key(b"\x1b")  # annulla le modifiche al dialog
            session.key(F2)
            session.type("scelto.txt")
            session.key(ENTER)
            assert (root / "scelto.txt").read_text() == "alfa uno.txt"
        finally:
            session.close()


def test_filter_names_and_reset():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "ALPHA.txt").write_text("alpha")
        (root / "beta.txt").write_text("beta")
        session = Session(root)
        try:
            session.key(b"\x06")
            session.type("alph")
            start = len(session.output)
            session.type("a")
            session.key(ENTER)
            assert b"ALPHA.txt" in session.output[start:]
            assert b"beta.txt" not in session.output[start:]
            session.key(F3)
            session.key(F8)
            session.type("y")
            session.key(ENTER)
            assert not (root / "ALPHA.txt").exists()
            assert (root / "beta.txt").exists()
            session.key(b"\x06")
            session.key(ENTER)
            session.key(F2)
            session.type("reset.txt")
            session.key(ENTER)
            assert (root / "reset.txt").read_text() == "beta"
        finally:
            session.close()


def test_dual_move_directory_and_failure_reasons():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        session = Session(src, cols=120)
        try:
            session.key(F6)
            assert b"Source and destination are the same directory" in session.output
            assert (src / "tree" / "deep.txt").exists()
            session.key(b"\t")
            session.key(LEFT)
            session.key(UP)  # il padre evidenzia src; dest e' la voce precedente
            session.key(ENTER)
            session.key(b"\t")
            session.key(F6)
            assert (dst / "tree" / "deep.txt").read_text() == "profondo"
            assert not (src / "tree").exists()
            (src / "tree").mkdir()
            (src / "tree" / "keep.txt").write_text("conserva")
            session.key(b"r")
            session.key(F6)
            assert b"Name already exists" in session.output
            assert (src / "tree" / "keep.txt").read_text() == "conserva"
            assert (dst / "tree" / "deep.txt").read_text() == "profondo"
        finally:
            session.close()


def test_dual_copy_move_and_independent_selection():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        session = Session(src, cols=120)
        try:
            session.key(F3)  # seleziona tree a sinistra e avanza
            session.key(F3)  # seleziona alpha
            session.key(b"\t")
            session.key(LEFT)
            session.key(UP)  # il padre evidenzia src; dest e' la voce precedente
            session.key(ENTER)  # dest a destra
            session.key(b"\t")
            session.key(F5)  # copia subito nell'altro pannello
            assert (dst / "tree" / "deep.txt").read_text() == "profondo"
            assert (dst / "alpha.txt").read_text() == "alpha"
            assert (src / "alpha.txt").exists()
            session.key(END)
            session.key(F6)  # sposta file space.txt
            assert (dst / "file space.txt").read_text() == "spazi"
            assert not (src / "file space.txt").exists()
            session.key(b"\t")
            session.key(END)
            session.key(F6)  # trasferimento nella direzione inversa
            assert (src / "file space.txt").exists()
            assert not (dst / "file space.txt").exists()
        finally:
            session.close()


def test_dual_filter_and_mouse_focus():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "alpha.txt").write_text("alpha")
        (root / "beta.txt").write_text("beta")
        session = Session(root, cols=120)
        try:
            session.key(b"\x06")
            session.type("alpha")
            session.key(ENTER)
            session.mouse(0, 70, 6)  # beta nel pannello destro non filtrato
            session.key(F2)
            session.type("gamma.txt")
            session.key(ENTER)
            assert (root / "gamma.txt").read_text() == "beta"
            session.key(b"\t")
            session.key(F2)
            session.type("filtered.txt")
            session.key(ENTER)
            assert (root / "filtered.txt").read_text() == "alpha"
        finally:
            session.close()



def test_resize_preserves_panes_and_selection():
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = fixture(pathlib.Path(tmp))
        session = Session(src, cols=120)
        try:
            session.key(F3)  # tree a sinistra
            session.key(b"\t")
            session.key(LEFT)
            session.key(UP)  # il padre evidenzia src; dest e' la voce precedente
            session.key(ENTER)  # dest a destra
            session.resize(80)
            session.key(F7)
            session.type("narrow")
            session.key(ENTER)
            assert (dst / "narrow").is_dir()
            session.resize(121)
            session.key(b"\t")
            session.key(F5)
            assert (dst / "tree" / "deep.txt").read_text() == "profondo"
            assert not (dst / "alpha.txt").exists()
        finally:
            session.close()


def test_dual_no_overwrite_and_literal_filter():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        src, dst = fixture(root)
        (src / "[a].txt").write_text("letterale")
        (dst / "[a].txt").write_text("esistente")
        session = Session(src, cols=120)
        try:
            session.key(b"\t")
            session.key(LEFT)
            session.key(UP)  # il padre evidenzia src; dest e' la voce precedente
            session.key(ENTER)
            session.key(b"\t")
            session.key(b"\x06")
            session.type("[a]")
            session.key(ENTER)
            session.key(F6)
            assert (src / "[a].txt").read_text() == "letterale"
            assert (dst / "[a].txt").read_text() == "esistente"
            session.key(b"\x06")
            session.type("nessuna-corrispondenza")
            session.key(ENTER)
            session.key(F8)
            assert b"Select an item first" in session.output[-3000:]
        finally:
            session.close()



def test_ctrl_h_hidden_files_and_filter():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / ".hidden.txt").write_text("segreto")
        (root / ".hidden-dir").mkdir()
        (root / "visible.txt").write_text("visibile")
        session = Session(root)
        try:
            start = len(session.output)
            session.key(b"\x08")
            screen = session.output[start:]
            assert b".hidden.txt" not in screen
            assert b".hidden-dir" not in screen
            assert b"visible.txt" in screen
            session.key(b"\x06")
            session.type("hidden")
            start = len(session.output)
            session.key(ENTER)
            assert b".hidden.txt" not in session.output[start:]
            start = len(session.output)
            session.key(b"\x08")
            assert b".hidden.txt" in session.output[start:]
            assert b"/.hidden-dir" in session.output[start:]
            assert b"visible.txt" not in session.output[start:]
        finally:
            session.close()


def test_hidden_shortcuts_share_panes_and_resize():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        src, dest = fixture(root)
        (src / ".secret-left").write_text("needle")
        (dest / ".secret-right").write_text("needle")
        session = Session(src, cols=120)
        try:
            session.key(b"\t")
            session.key(LEFT)
            session.key(UP)
            session.key(ENTER)  # dest nel pannello destro
            for _ in range(2):
                session.key(b"\x06")
                session.key(b"\t")
                session.type("needle")
                session.key(ENTER)
                session.key(b"\t")
            start = len(session.output)
            session.key(b"\x08")
            assert b"Hidden files hidden." in session.output[start:]
            assert b".secret-" not in session.output[start:]
            session.resize(80)
            start = len(session.output)
            session.key(b"\x1b.")
            assert b".secret-right" in session.output[start:]
            session.resize(120)
            start = len(session.output)
            session.key(b"\t")
            assert b".secret-left" in session.output[start:]
            assert b".secret-right" in session.output[start:]
            assert b"alpha.txt" not in session.output[start:]
        finally:
            session.close()



def test_filter_clears_on_choice_and_keeps_current_file():
    for choice in (F3, ENTER, "mouse"):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "alpha.txt").write_text("intatto")
            (root / "target.txt").write_text("scelto")
            session = Session(root)
            try:
                session.key(b"\x06")
                session.type("target")
                session.key(ENTER)
                start = len(session.output)
                if choice == "mouse":
                    session.mouse(0, 10, 5)
                else:
                    session.key(choice)
                assert b"alpha.txt" in session.output[start:], "Filtro non azzerato"
                session.key(F2)
                session.type("scelto.txt")
                session.key(ENTER)
                assert (root / "scelto.txt").read_text() == "scelto"
                assert (root / "alpha.txt").read_text() == "intatto"
            finally:
                session.close()


def test_filter_clears_on_directory_open_and_double_click():
    for mouse in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "a-other").mkdir()
            (root / "target").mkdir()
            (root / "target" / "inside.txt").write_text("visibile")
            session = Session(root)
            try:
                session.key(b"\x06")
                session.type("target")
                session.key(ENTER)
                if mouse:
                    session.mouse(0, 10, 5)
                    session.mouse(0, 10, 5)
                else:
                    session.key(ENTER)
                assert b"inside.txt" in session.output[-6000:]
                session.key(F7)
                session.type("created")
                session.key(ENTER)
                assert (root / "target" / "created").is_dir()
            finally:
                session.close()


def test_english_help_and_delete_confirmation():
    help_text = subprocess.check_output([SCRIPT, "--help"], env={**os.environ, "LC_ALL": "C.UTF-8"})
    assert b"Usage: fm" in help_text
    assert b"Environment options:" in help_text
    assert b"Ctrl+h / Alt+." in help_text
    assert b"Ctrl+x then c" in help_text
    assert b"Ctrl+x then s" in help_text
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        target = root / "keep.txt"
        target.write_text("keep")
        session = Session(root)
        try:
            session.key(F8)
            assert b"Delete 1 item(s)? y/N:" in session.output
            session.key(ENTER)
            assert target.exists()
            session.key(F8)
            session.key(b"y" + ENTER)
            assert not target.exists()
        finally:
            session.close()


if __name__ == "__main__":
    test_config = tempfile.TemporaryDirectory(prefix="fm-test-config-")
    os.environ["XDG_CONFIG_HOME"] = test_config.name
    tests = [test_config_created_and_loaded_on_startup,
             test_english_help_and_delete_confirmation, test_content_filter_panes_cache_and_refresh, test_filter_dialog_mouse_buttons_and_editing, test_filter_dialog_content_and_actions, test_filter_dialog_cancel_resize_and_content_only, test_connection_shortcuts_create_open_rename_delete_and_restart, test_connection_shortcuts_existing_broken_and_duplicate, test_question_help_scroll_resize_and_return, test_remote_bookmark_uri_reconnects_to_saved_directory, test_bookmark_requires_a_source_pane, test_open_document_by_keyboard_and_double_click, test_open_document_error_and_broken_link, test_real_gio_uses_isolated_mime_association, test_scrolling_redraws_only_active_list, test_queued_navigation_keeps_following_command_responsive, test_escape_digit_and_insert_decoding, test_selection_keys_advance_and_stop_at_last_entry, test_escape_then_digit_with_typing_delay, test_selected_symlink_target_in_status_line, test_saved_connections_import_only_once, test_saved_connections_rename_delete_and_restart, test_saved_connection_opens_prefilled_dialog_without_password, test_connections_menu_above_root_and_local_return, test_remote_connection_dialog_password_hidden_and_cancel, test_single_pane_transfer_uses_marked_absolute_source, test_pending_transfer_does_not_fall_back_when_source_disappears, test_directory_memory_is_independent_between_panes, test_directory_remembers_cursor_after_reentry, test_directory_remembers_marks_and_drops_missing_files, test_f1_menu_mouse_scroll_and_resize, test_f1_mc_menu_context_macros_and_prompt, test_f1_mc_menu_tagged_and_opposite_directory, test_file_operations_retry_with_sudo, test_rename_dialog_edit_cancel_and_mouse, test_column_separators_continue_through_empty_rows, test_q_does_not_quit, test_filter_dialog_spaces_backspace_and_escape, test_filter_dialog_and_enter_opens_or_runs, test_parent_reselects_departed_directory, test_attributes_sudo_retry_and_cancel, test_ctrl_x_unified_dialog, test_permission_dialog_mouse_buttons_and_resize, test_chown_mc_lists_and_cancel, test_dual_move_directory_and_failure_reasons, test_size_and_modification_columns, test_filter_clears_on_choice_and_keeps_current_file,
             test_filter_clears_on_directory_open_and_double_click, test_ctrl_h_hidden_files_and_filter, test_hidden_shortcuts_share_panes_and_resize,
             test_resize_preserves_panes_and_selection, test_dual_no_overwrite_and_literal_filter,
             test_filter_names_and_reset, test_dual_copy_move_and_independent_selection,
             test_dual_filter_and_mouse_focus, test_editor_fallback_and_arguments, test_mouse_rename_directory_wide_bar,
             test_move_multiple_relative_destination, test_f2_rename_and_no_overwrite, test_f4_editor_interactive,
             test_f4_bundled_fmedit_save_and_return,
             test_move_no_overwrite_and_cancel, test_copy_multiple, test_cut_move, test_mkdir_and_delete, test_no_overwrite,
             test_filename_with_spaces, test_delete_cancelled, test_no_copy_into_self,
             test_mouse_double_click_opens_folder, test_mouse_button_mkdir,
             test_mouse_prompt_ignores_click, test_mouse_mark_copy,
             test_mouse_compact_bar_and_wheel, test_reference_palette_and_highlighting,
             test_no_color_fallback, test_ascii_fallback, test_ascii_no_color_cursor,
             test_hidden_and_mc_directory_prefix, test_mouse_exact_columns_and_rows,
             test_no_flicker_on_cursor_navigation,
             test_lynx_arrows_enter_and_back, test_millis_italian_decimal_comma,
             test_repeated_clicks_no_crash, test_execute_interactive_script,
             test_ctrl_x_chmod, test_ctrl_s_symlink, test_ctrl_x_chown_nonprivileged,
             test_f10_quits_and_restores_terminal, test_chmod_dialog_toggle_and_cancel,
             test_chown_dialog_group_tab_navigation]
    for test in tests:
        test()
        print(f"OK {test.__name__}")
    print(f"{len(tests)} tests passed")
