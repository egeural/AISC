import pytest

from app.project_files import patch_text, validate


@pytest.mark.parametrize(
    "bad",
    [
        "../main.py",
        "/tmp/main.py",
        "src/.env",
        "src/.git/index.ts",
        "node_modules/lib.js",
        "credentials.json",
        "a\\b.js",
        "test\nfile.js",
        "secret.ts",
        "hidden.pem",
        "src//x.ts",
        "app.py/../x.py",
    ],
)
def test_unsafe_paths(bad):
    with pytest.raises(ValueError):
        validate({bad: "test"})


@pytest.mark.parametrize(
    "bad", ["\x00", "password='abcdefgh'", "-----BEGIN RSA PRIVATE KEY", "x" * 65537]
)
def test_unsafe_contents(bad):
    with pytest.raises(ValueError):
        validate({"src/index.ts": bad})


def test_patch():
    diff = patch_text(
        {"src/main.ts": "old", "same.js": "abc"},
        {"src/main.ts": "new\n", "same.js": "abc", "new.md": "Hello\n"},
    )
    assert "same.js" not in diff
    assert "No newline at end of file" in diff
    assert "--- /dev/null\n+++ b/new.md" in diff


def test_labelled_files_are_kept_separate():
    from app.isolation import IsolationError
    from app.local_runtime import separate_file

    paths = ["main.py", "other.py"]
    raw = b"# main.py\ndef f(): return 1\n# other.py\ndef f(): return 2"
    assert separate_file(raw, paths[1], paths) == "def f(): return 2\n"
    with pytest.raises(IsolationError):
        separate_file(raw + b"\n# other.py\npass", paths[1], paths)
