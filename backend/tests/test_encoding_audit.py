# backend/tests/test_encoding_audit.py
"""Windows compatibility: text file I/O must name its encoding (default is cp1252 on Windows)."""
import ast
import pathlib

BACKEND = pathlib.Path(__file__).resolve().parents[1]
DIRS = ["app", "tests", "scripts", "migrations", "eval"]


def _binary_mode(call: ast.Call) -> bool:
    mode = call.args[1] if len(call.args) > 1 else next((k.value for k in call.keywords if k.arg == "mode"), None)
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "b" in mode.value


def offenders():
    out = []
    for d in DIRS:
        for path in (BACKEND / d).rglob("*.py") if (BACKEND / d).exists() else []:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                f = node.func
                name = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else None)
                if name not in ("open", "read_text", "write_text"):
                    continue
                if any(k.arg == "encoding" for k in node.keywords) or (name == "open" and _binary_mode(node)):
                    continue
                out.append(f"{path.relative_to(BACKEND)}:{node.lineno} {name}()")
    return out


def test_text_io_declares_encoding():
    assert offenders() == []
