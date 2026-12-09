#!/usr/bin/env python3
"""Exercise the graphical fm.kui entry point on a Kitty-protocol PTY."""
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time


FM_KUI = Path(__file__).resolve().parents[1] / "fm.kui"
QUERY = re.compile(rb"\x1b_Gi=(\d+),s=1,v=1,a=q,")
FRAME = re.compile(rb"\x1b_G(?:a=T,[^;]*,)?m=0;[A-Za-z0-9+/=]+\x1b\\")
F10 = b"\x1b[21~"


class Session:
    def __init__(self, path, config, renderer, editor):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                self.resize(120)
                env = dict(os.environ, XDG_CONFIG_HOME=str(config), LC_ALL="C.UTF-8",
                           TERM="xterm-kitty", KITTYUI=renderer, EDITOR=str(editor))
                for key in ("NO_COLOR", "ABFM_NO_COLOR", "ABFM_NO_ALT_SCREEN"):
                    env.pop(key, None)
                os.execve(FM_KUI, [FM_KUI, path], env)
            finally:
                os._exit(127)
        self.tty = termios.tcgetattr(self.fd)
        self.output = b""
        self.waited = False

    def resize(self, columns):
        fd = self.fd if self.fd > 0 else 0
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, columns, columns * 9, 432))

    def until(self, condition):
        deadline = time.monotonic() + 6
        while not condition(self.output) and time.monotonic() < deadline:
            if select.select([self.fd], [], [], 0.1)[0]:
                try:
                    chunk = os.read(self.fd, 65536)
                    if not chunk:
                        break
                    self.output += chunk
                except OSError:
                    break
        assert condition(self.output), (self.output[:350], self.output[-350:])

    def ready(self):
        self.until(QUERY.search)
        image_id = QUERY.search(self.output)[1]
        os.write(self.fd, b"\x1b_Gi=" + image_id + b";OK\x1b\\\x1b[?1;2c")
        self.until(FRAME.search)
        assert b"Last modified" not in self.output

    def key(self, key, *, paint=True):
        offset = len(self.output)
        os.write(self.fd, key)
        if paint:
            self.until(lambda output: FRAME.search(output, offset))

    def finish(self):
        self.key(F10, paint=False)
        self.until(lambda output: output.endswith(b"\x1b[?1049l"))
        _, status = os.waitpid(self.pid, 0)
        self.waited = True
        assert os.waitstatus_to_exitcode(status) == 0
        assert termios.tcgetattr(self.fd) == self.tty

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if not self.waited:
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(self.pid, 0)
        os.close(self.fd)


def main(renderer):
    help_text = subprocess.check_output([FM_KUI, "--help"])
    assert b"Usage: fm.kui" in help_text
    with tempfile.TemporaryDirectory(prefix="fm-kui-test-") as directory:
        sandbox = Path(directory)
        root = sandbox / "root"
        source, target = root / "a-in", root / "b-out"
        source.mkdir(parents=True)
        target.mkdir()
        name = 'quote"\\à.txt'
        (source / name).write_text("keep")
        (source / ".hidden").touch()
        editor = sandbox / "editor"
        editor.write_text('#!/bin/sh\ntest -t 0 && test -t 1 || exit 1\n'
                          'printf "EDITOR ACTIVE\\n"\nread -r content\nprintf "%s" "$content" > "$1"\n')
        editor.chmod(0o755)
        with Session(root, sandbox / "config", renderer, editor) as session:
            session.ready()
            session.key(b"\r")  # Left pane: a-in.
            session.key(b"\x1b[<0;70;6M")  # Right pane: select b-out with the mouse.
            session.key(b"\r")
            session.key(b"\t")
            session.key(b"\x1b[F")  # Visible file after the dotfile.
            session.key(b"\x1b[15~")
            assert (target / name).read_text() == "keep"

            session.key(b"\x1b[F")
            session.key(b"\x1bOQ")
            session.key("modificato è.txt\r".encode())
            renamed = source / "modificato è.txt"
            session.until(lambda _: renamed.exists())
            assert not (source / name).exists()
            session.key(b"\x1bOS", paint=False)
            session.until(lambda output: b"EDITOR ACTIVE" in output)
            session.key(b"edited\r")
            assert renamed.read_text() == "edited"

            offset = len(session.output)
            session.resize(72)
            session.until(lambda output: re.search(rb"c=72,r=24", output[offset:]))
            session.key(b"\x06")
            session.key(b"modificato\r")
            session.key(b"\x1b[19~")
            session.key(b"\r")
            assert renamed.exists()
            session.key(b"\x1b[19~")
            session.key(b"y\r")
            session.until(lambda _: not renamed.exists())
            assert (source / ".hidden").exists()
            session.key(b"\x1b[<0;40;21M")  # Mkdir button in the compact action bar.
            session.key(b"new folder\r")
            session.until(lambda _: (source / "new folder").is_dir())
            session.finish()
    print("fm.kui Kitty PTY integration passed")


if __name__ == "__main__":
    main(sys.argv[1])
