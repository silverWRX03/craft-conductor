"""Copying files out of a server's folder while the server may be running (a backup, an export, the copy an
update is rehearsed on). Its files come and go, change size, and some are locked: LuckPerms locks its database,
and Windows then refuses other programs a plain read. One such file made the whole backup fail (#572).

* a file that's gone by the time it's its turn is left out: FileNotFoundError, for the caller to pass over;
* a locked file is read through a mapping, which Windows allows. A megabyte at a time, each mapped for a moment
  only: while a file is mapped, the program that has it can't shorten it;
* a file that got shorter meanwhile is filled up with zeros to the size already said; one that grew is cut there.
"""

from __future__ import annotations

import mmap
import os
import shutil
from pathlib import Path

CHUNK = 1 << 20


class LiveFile:
    """A file to copy, read as it is now. Opening it reads its first piece, so one that can't be read raises here,
    before anything about it is written (an OSError with the file's name)."""

    def __init__(self, path):
        self.path = Path(path)
        self._f = open(self.path, "rb", buffering=0)  # (unbuffered: where a refused read was is known exactly)
        try:
            self.size = os.fstat(self._f.fileno()).st_size
            self._at = 0
            self._buf = self._more()
        except BaseException:
            self._f.close()
            raise

    def __enter__(self) -> LiveFile:
        return self

    def __exit__(self, *exc) -> None:
        self._f.close()

    def _more(self) -> bytes:
        """The next piece from the disk (b"" at the end)."""
        want = min(CHUNK, self.size - self._at)
        if want <= 0:
            return b""
        try:
            try:
                data = self._f.read(want)
            except PermissionError:
                if os.name != "nt":
                    raise
                data = self._mapped(want)
                self._f.seek(self._at + len(data))
        except OSError as e:
            if e.filename is None:  # (a read's error doesn't say which file)
                e.filename = str(self.path)
            raise
        self._at += len(data)
        return data

    def _mapped(self, want: int) -> bytes:
        start = self._at - self._at % mmap.ALLOCATIONGRANULARITY
        end = min(self._at + want, os.fstat(self._f.fileno()).st_size)
        if end <= self._at:
            return b""
        try:
            with mmap.mmap(self._f.fileno(), end - start, access=mmap.ACCESS_READ, offset=start) as m:
                return m[self._at - start:]
        except ValueError as e:  # (it got shorter just now)
            raise PermissionError(13, f"it's locked by another program ({e})", str(self.path)) from None

    def read(self, n: int = -1) -> bytes:
        """The next n bytes: always that many up to the size the file had when it was opened."""
        left = self.size - self._at + len(self._buf)
        n = left if n is None or n < 0 else min(n, left)
        out = bytearray()
        while len(out) < n:
            if not self._buf:
                self._buf = self._more()
                if not self._buf:  # (shorter than it was)
                    missing = n - len(out)
                    self._at += missing
                    return bytes(out) + b"\0" * missing
            take = n - len(out)
            out += self._buf[:take]
            self._buf = self._buf[take:]
        return bytes(out)


def copy(src, dst) -> None:
    """shutil.copy2 for a file of a running server."""
    with LiveFile(src) as f, open(dst, "wb") as out:
        shutil.copyfileobj(f, out, CHUNK)
    shutil.copystat(src, dst)
