"""Safe writes of the cache files."""

from __future__ import annotations

from pathlib import Path

import pytest

from tper_cli.files import write_atomic


def test_atomic_write_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "cache" / "a.json"
    write_atomic(target, b"1")
    monkeypatch.setattr("os.replace", lambda *_: (_ for _ in ()).throw(OSError("full")))
    with pytest.raises(OSError, match="full"):
        write_atomic(target, b"2")
    assert target.read_bytes() == b"1" and list(target.parent.iterdir()) == [target]
