"""Relative paths are data. Never resolve them against the host filesystem."""

import re
from difflib import unified_diff

from app.projects import ProjectFiles

EXTENSIONS = {"js", "jsx", "ts", "tsx", "json", "md", "css", "html", "py", "mjs", "cjs"}
UNSAFE = re.compile(
    r"node_modules|vendor|dist|build|coverage|__pycache__|venv|target|"
    r".*(?:secret|credential|password|private.key|token|auth.json|lock.json).*",
    re.I,
)
SENSITIVE = re.compile(
    r"-----BEGIN [\w ]*PRIVATE KEY|(?:sk-|gh[pousr]_|github_pat_|AKIA)[\w-]{12,}|"
    r"(?:password|api[_-]?key|secret|access[_-]?token)[\"']?\s*[:=]\s*[\"'][^'\"]{6,}",
    re.I,
)


def allowed(path):
    parts = path.split("/")
    return (
        len(path) <= 180
        and "." in parts[-1]
        and path.rsplit(".", 1)[-1].lower() in EXTENSIONS
        and all(
            re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", p)
            and not p.endswith(".")
            and not UNSAFE.fullmatch(p)
            for p in parts
        )
    )


def validate(files):
    if not 1 <= len(files) <= 500 or len({p.lower() for p in files}) != len(files):
        raise ValueError("Choose 1–500 distinct files.")
    size = 0
    for path, body in files.items():
        if not allowed(path) or "\x00" in body or SENSITIVE.search(body):
            raise ValueError("Unsupported path, binary content or possible credential.")
        length = len(body.encode())
        if length > 65536:
            raise ValueError("Individual files must be at most 64 KiB.")
        size += length
    if size > 4194304:
        raise ValueError("Project copy exceeds 4 MiB.")


def capture(db, task, paths, revision):
    row = db.get(ProjectFiles, task.project_id, with_for_update=True)
    if not row or row.revision != revision:
        raise ValueError("Refresh the project file list before starting.")
    if (
        not 1 <= len(paths) <= 5
        or len(set(paths)) != len(paths)
        or not all(map(allowed, paths))
    ):
        raise ValueError("Choose one to five distinct supported paths.")
    if any(len(row.files.get(p, "").encode()) > 4000 for p in paths):
        raise ValueError(
            "Large files are context only. Choose targets up to 4,000 bytes."
        )
    validate(row.files | dict.fromkeys(paths, ""))
    # Include bounded related context and the manifest, never the entire checkout.
    terms = set(
        re.findall(
            r"[a-z0-9_]{3,}",
            (task.title + " " + task.description + " " + " ".join(paths)).lower(),
        )
    )

    def score(p):
        return -sum(t in p.lower() for t in terms)

    related = sorted((p for p in row.files if p not in paths), key=score)
    return {
        "revision": revision,
        "targets": paths,
        "before": {p: row.files[p] for p in paths if p in row.files},
        "tree": list(row.files),
        "context": {p: row.files[p][:350] for p in related[:4]},
    }


def patch_text(before, after):
    result = []
    for path, code in sorted(after.items()):
        if not allowed(path):
            raise ValueError("Invalid file path.")
        if before.get(path) == code:
            continue
        diff = unified_diff(
            before.get(path, "").splitlines(True),
            code.splitlines(True),
            fromfile="a/" + path if path in before else "/dev/null",
            tofile="b/" + path,
        )
        result.extend(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
            for line in diff
        )
    return "".join(result)
