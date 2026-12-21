"""Read a native selection without accepting host paths from HTTP clients."""

import hashlib
import json
import os
import re
import secrets
import stat
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from app.project_files import SENSITIVE, allowed
from app.terminal_client import choose

# Keep credentials and control sequences out of previews, replies and diffs.
PRIVATE = re.compile(
    r"\b(?:Bearer\s+\S+|(?:api[_-]?key|password|passwd|secret|token|authorization)"
    r"""["']?\s*[:=]\s*["']?[^\s"']{5,}|[a-z]+://[^/\s]+:[^/\s]+@)"""
    r"|\b(?:xox[baprs]-|AIza|eyJ)[A-Za-z0-9._-]{16,}",
    re.I,
)


def safe(text):
    return not (SENSITIVE.search(text) or PRIVATE.search(text)) and all(
        c.isprintable() or c in "\r\n\t" for c in text
    )


@dataclass(frozen=True)
class Folder:
    task_id: UUID
    root: Path
    identity: tuple[int, int]
    expires: float


@dataclass
class Scan:
    files: dict[str, str]
    skipped: int


def scan(folder: Folder) -> Scan:
    files = {}
    size = skipped = visited = 0
    root = os.open(folder.root, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        info = os.fstat(root)
        if (info.st_dev, info.st_ino) != folder.identity:
            raise ValueError

        def fail(error):
            raise error

        for base, dirs, names, fd in os.fwalk(".", dir_fd=root, onerror=fail):
            visited += len(names) + len(dirs)
            if visited > 15000:
                raise ValueError
            prefix = "" if base == "." else base[2:] + "/"
            dirs[:] = [d for d in dirs if allowed(prefix + d + "/file.js")]
            for name in names:
                path = prefix + name
                if not allowed(path) or not safe(path):
                    skipped += 1
                    continue
                try:
                    meta = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if (
                        not stat.S_ISREG(meta.st_mode)
                        or meta.st_nlink != 1
                        or meta.st_size > 65536
                    ):
                        skipped += 1
                        continue
                    file = os.open(
                        name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd
                    )
                    with os.fdopen(file, "rb") as stream:
                        opened = os.fstat(file)
                        if not os.path.samestat(opened, meta) or opened.st_nlink != 1:
                            raise ValueError
                        body = stream.read(65537)
                    text = body.decode()
                except (FileNotFoundError, UnicodeDecodeError):
                    skipped += 1
                    continue
                if len(body) > 65536 or not safe(text):
                    skipped += 1
                    continue
                size += len(body)
                if size > 4194304 or len(files) >= 500:
                    raise ValueError
                files[path] = text
    finally:
        os.close(root)
    return Scan(files, skipped)


def changes(before, after):
    return [
        {
            "path": path,
            "kind": (
                "added"
                if path not in before
                else "removed"
                if path not in after
                else "modified"
            ),
        }
        for path in sorted(before.keys() | after.keys())
        if before.get(path) != after.get(path)
    ]


def digest(provider, prompt, token, versions):
    return hashlib.sha256(
        json.dumps([provider, prompt, token, versions]).encode()
    ).hexdigest()


_lock = threading.Lock()
_folders: dict[str, Folder] = {}


def select_folder(tid):
    path = choose()
    info = path.stat()
    folder = Folder(tid, path, (info.st_dev, info.st_ino), time.monotonic() + 600)
    result = scan(folder)
    if not result.files:
        raise ValueError
    token = secrets.token_urlsafe(32)
    with _lock:
        for key, entry in list(_folders.items()):
            if entry.expires <= time.monotonic() or entry.task_id == tid:
                del _folders[key]
        if len(_folders) >= 16:
            raise ValueError
        _folders[token] = folder
    return {
        "token": token,
        "folder": path.name if safe(path.name) else "Selected folder",
        "files": [
            {"path": key, "bytes": len(value.encode())}
            for key, value in sorted(result.files.items())
        ],
        "skipped": result.skipped,
    }


def lookup(tid, token, *, consume=False):
    with _lock:
        folder = _folders.get(token)
        if not folder or folder.task_id != tid or folder.expires <= time.monotonic():
            raise ValueError
        if consume:
            del _folders[token]
        return folder
