"""W5b: the loader is wired to the canonical seal protocol (Item 9's
``contracts.verify.verify_package``, imported from the package's own
``contracts/verify.py`` copy — INV-8/B3, design.md `packages/teax-simkit
design`), not the retired inlined hash check.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from simkit.evaluation.package_load import (
    ProvisionalPackageLoader,
    SealVerificationError,
)

from .conftest import FIXTURE_DIR


def _copy_package(dest: Path) -> Path:
    package_dir = dest / "package_live"
    shutil.copytree(FIXTURE_DIR, package_dir)
    return package_dir


def test_sealed_package_loads_with_verification_on(tmp_path):
    package_dir = FIXTURE_DIR
    loader = ProvisionalPackageLoader(
        package_dir=package_dir, package_name="wi014_s4", link_root=tmp_path / "link"
    )

    module, fingerprint = loader.load()

    assert module.__name__ == "wi014_s4"
    assert fingerprint


def test_tampered_artifact_fails_with_named_diagnostic(tmp_path):
    package_dir = _copy_package(tmp_path)
    (package_dir / "primitives.py").write_text("MUTATED\n")
    loader = ProvisionalPackageLoader(
        package_dir=package_dir, package_name="wi014_s4", link_root=tmp_path / "link"
    )

    with pytest.raises(SealVerificationError, match="TAMPER"):
        loader.load()


def test_unhashed_extra_file_fails_with_named_diagnostic(tmp_path):
    package_dir = _copy_package(tmp_path)
    (package_dir / "extra_file.py").write_text("# not part of the seal\n")
    loader = ProvisionalPackageLoader(
        package_dir=package_dir, package_name="wi014_s4", link_root=tmp_path / "link"
    )

    with pytest.raises(SealVerificationError, match="EXTRA"):
        loader.load()


def test_delayed_import_survives_temporary_link_cleanup(tmp_path):
    import sys
    from importlib import import_module
    from tempfile import TemporaryDirectory

    before = sys.path.copy()
    with TemporaryDirectory() as root:
        first, _ = ProvisionalPackageLoader(FIXTURE_DIR, "wi014_s4", Path(root)).load()
    second, _ = ProvisionalPackageLoader(FIXTURE_DIR, "wi014_s4", tmp_path).load()
    assert first is second
    child = import_module("wi014_s4.handwritten")
    assert Path(child.__file__).parent == FIXTURE_DIR / "handwritten"
    assert sys.path == before


def test_identical_sealed_copies_share_classes(tmp_path):
    original, digest = ProvisionalPackageLoader(FIXTURE_DIR, "wi014_s4", tmp_path / "first").load()
    duplicate, other = ProvisionalPackageLoader(
        _copy_package(tmp_path), "wi014_s4", tmp_path / "other"
    ).load()
    assert original is duplicate
    assert digest == other


def test_recheck_active_tree_before_sharing_imports(tmp_path, monkeypatch):
    original, _ = ProvisionalPackageLoader(FIXTURE_DIR, "wi014_s4", tmp_path / "first").load()
    tree = _copy_package(tmp_path)
    monkeypatch.setattr(original, "__file__", str(tree / "__init__.py"))
    (tree / "primitives.py").write_text("changed")
    with pytest.raises(SealVerificationError, match="TAMPER"):
        ProvisionalPackageLoader(FIXTURE_DIR, "wi014_s4", tmp_path / "other").load()


def test_changed_revision_requires_fresh_interpreter(tmp_path, monkeypatch):
    loader = ProvisionalPackageLoader(FIXTURE_DIR, "wi014_s4", tmp_path)
    loader.load()
    monkeypatch.setattr(ProvisionalPackageLoader, "_verify_seal", lambda self: "changed")
    with pytest.raises(SealVerificationError, match="another tree or revision"):
        loader.load()


def test_initialization_failure_cleans_partial_imports(tmp_path, monkeypatch):
    import sys

    name = "partial_import_test_package"
    (tmp_path / "__init__.py").write_text(
        "from . import inner\nraise ValueError('failed initialization')\n"
    )
    (tmp_path / "inner.py").write_text("value=3\n")
    loader = ProvisionalPackageLoader(tmp_path, name, tmp_path / "link")
    monkeypatch.setattr(ProvisionalPackageLoader, "_verify_seal", lambda self: "isolated")
    with pytest.raises(ValueError, match="failed initialization"):
        loader.load()
    assert name not in sys.modules and name + ".inner" not in sys.modules


def test_expired_original_requires_a_fresh_process(tmp_path, monkeypatch):
    import sys
    from tempfile import TemporaryDirectory

    # Simulate the first import in a fresh interpreter even when a prior
    # test has already loaded the fixture or one of its children.
    name = "wi014_s4"
    for key in list(sys.modules):
        if key == name or key.startswith(name + "."):
            monkeypatch.delitem(sys.modules, key)
    try:
        with TemporaryDirectory(dir=tmp_path) as root:
            tree = _copy_package(Path(root))
            original, _ = ProvisionalPackageLoader(tree, name, tmp_path).load()
            assert Path(original.__file__).parent == tree
        assert not tree.exists()
        with pytest.raises(SealVerificationError, match="original package directory") as error:
            ProvisionalPackageLoader(FIXTURE_DIR, name, tmp_path).load()
        assert "fresh process" in str(error.value)
        assert str(tree) in str(error.value)
        assert sys.modules[name] is original
        assert isinstance(error.value.__cause__, SealVerificationError)
    finally:
        for key in list(sys.modules):
            if key == name or key.startswith(name + "."):
                sys.modules.pop(key)
