"""Symbolic links to folders for the tests, on a Windows account that can't make them too: a junction leads there then,
and Python is told of it what it says of a symbolic link (lstat, readlink, tarfile). Opening files by way of it is real."""
import os
import stat
import tarfile
from pathlib import Path

import pytest

_written: dict[str, str] = {}  # (what such a link says, as it was written)


def folder_link(monkeypatch, link: Path, to: str | Path) -> bool:
    """``link`` leads to the folder ``to``: a full path, or one from the folder the link is in. Whether it's a real one."""
    try:
        os.symlink(to, link, target_is_directory=True)
        return True
    except OSError:
        if os.name != "nt":
            pytest.skip("no symbolic links here")
    if not hasattr(os.lstat, "stands_in"):
        _stand_in(monkeypatch)
    _junction(str(to), link)
    return False


def _key(path) -> str:
    return os.path.normcase(os.path.abspath(path))


def _junction(to: str, link) -> None:
    import _winapi
    there = os.path.normpath(os.path.join(os.path.dirname(link), to))
    if missing := not os.path.exists(there):  # (a junction is made to a folder that's there; it can go after)
        os.mkdir(there)
    _winapi.CreateJunction(there, str(link))
    if missing:
        os.rmdir(there)
    _written[_key(link)] = to


def _stand_in(monkeypatch) -> None:
    lstat, readlink, gettarinfo = os.lstat, os.readlink, tarfile.TarFile.gettarinfo

    def is_junction(path) -> bool:
        try:
            return lstat(path).st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
        except (OSError, ValueError):
            return False

    def says(path, **kw):
        return _written.get(_key(path)) or readlink(path, **kw).removeprefix("\\\\?\\")

    def link_lstat(path, **kw):
        st = lstat(path, **kw)
        if not is_junction(path):
            return st
        return os.stat_result([stat.S_IFLNK | 0o777, *list(st)[1:]], {
            "st_file_attributes": st.st_file_attributes, "st_reparse_tag": stat.IO_REPARSE_TAG_SYMLINK,
            "st_mtime_ns": st.st_mtime_ns, "st_atime_ns": st.st_atime_ns})
    link_lstat.stands_in = True

    def info(self, name=None, arcname=None, fileobj=None):
        if name is None or not is_junction(name):
            return gettarinfo(self, name, arcname, fileobj)
        found = self.tarinfo(str(arcname or name).replace(os.sep, "/").lstrip("/"))
        found.type, found.mode, found.linkname = tarfile.SYMTYPE, 0o777, says(name).replace(os.sep, "/")
        return found
    monkeypatch.setattr(os, "lstat", link_lstat)
    monkeypatch.setattr(os, "readlink", says)
    monkeypatch.setattr(os, "symlink", lambda to, link, target_is_directory=False, **kw: _junction(str(to), link))
    monkeypatch.setattr(os.path, "islink", is_junction)
    monkeypatch.setattr(Path, "is_symlink", is_junction)
    if hasattr(os.path, "isjunction"):
        monkeypatch.setattr(os.path, "isjunction", lambda path: False)
    monkeypatch.setattr(tarfile.TarFile, "gettarinfo", info)
