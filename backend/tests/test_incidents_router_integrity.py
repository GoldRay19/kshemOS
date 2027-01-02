"""Regression tests for #1015: incidents router BOM, markers, and route uniqueness."""
import ast
from collections import Counter
from pathlib import Path
import py_compile
import re

BACKEND_APP = Path(__file__).resolve().parents[1] / "app"
STRAY_MARKER = re.compile(r"^\s*(?:<{7}|>{7}|(?:feat|fix)/[A-Za-z0-9._-]+)\s*$", re.MULTILINE)


def test_core_incident_modules_compile_without_bom_or_merge_markers():
    for rel in ("main.py", "models.py", "routers/incidents.py"):
        path = BACKEND_APP / rel
        raw = path.read_bytes()
        assert b"\xef\xbb\xbf" not in raw[1:], f"{rel} contains a mid-file UTF-8 BOM"
        py_compile.compile(str(path), doraise=True)
        text = raw.decode("utf-8-sig")
        assert not STRAY_MARKER.search(text), f"{rel} contains a stray merge/branch marker"


def test_incidents_router_defines_unique_routes():
    path = BACKEND_APP / "routers" / "incidents.py"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    routes = Counter()

    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if (
                isinstance(dec, ast.Call)
                and isinstance(dec.func, ast.Attribute)
                and isinstance(dec.func.value, ast.Name)
                and dec.func.value.id == "router"
                and dec.args
                and isinstance(dec.args[0], ast.Constant)
                and isinstance(dec.args[0].value, str)
            ):
                routes[(dec.func.attr.upper(), dec.args[0].value)] += 1

    duplicates = {sig: count for sig, count in routes.items() if count > 1}
    assert duplicates == {}, f"Duplicate /api/incidents routes found: {duplicates}"
