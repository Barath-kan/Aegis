"""Guard against the circular import that let the app pass every test yet
fail to boot under uvicorn.

The in-process test suite imports app.db.base early (via conftest), which
happens to resolve the models<->base cycle. uvicorn imports app.main first,
which pulls app.api.deps before app.db.base and triggered:

    ImportError: cannot import name 'Persona' from partially initialized
    module 'app.models.persona' (circular import)

So the whole suite is blind to it -- the import order that breaks is exactly
the one pytest never uses. These tests spawn a FRESH interpreter and import
in production order, which is the only faithful reproduction.
"""
import pathlib
import subprocess
import sys

# The backend package root (…/backend), so the child process resolves `app`
# exactly as `uvicorn app.main:app` does from /srv in the container.
_BACKEND = pathlib.Path(__file__).resolve().parents[1]


def _fresh_import(module: str) -> subprocess.CompletedProcess:
    # A subprocess gets its own empty sys.modules, so the import ORDER is
    # reproduced faithfully -- which is the whole point, since the cycle only
    # triggers on one order. Run from the backend root so `app` is importable.
    return subprocess.run(
        [sys.executable, "-c", f"import {module}"],
        capture_output=True,
        text=True,
        cwd=str(_BACKEND),
    )


def test_app_main_imports_in_a_clean_interpreter():
    """This is what `uvicorn app.main:app` does. If it fails, the container
    never serves a single request, regardless of how many tests pass."""
    r = _fresh_import("app.main")
    assert r.returncode == 0, (
        "app.main failed to import in a fresh interpreter -- the app cannot "
        f"boot under uvicorn.\nSTDERR:\n{r.stderr}"
    )


def test_deps_module_imports_first_without_base():
    """uvicorn reaches app.api.deps before app.db.base. Importing deps first
    must not raise -- that exact order was the circular-import trigger."""
    r = _fresh_import("app.api.deps")
    assert r.returncode == 0, (
        "app.api.deps failed to import first -- circular import regressed.\n"
        f"STDERR:\n{r.stderr}"
    )


def test_models_package_registers_all_tables():
    """Importing app.models must populate Base.metadata for create_all and
    Alembic autogenerate, now that app.db.base no longer imports models."""
    code = (
        "import app.models; from app.db.base import Base; "
        "t=set(Base.metadata.tables); "
        "assert {'users','personas','documents'} <= t, t; print('ok')"
    )
    r = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=str(_BACKEND),
    )
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr
