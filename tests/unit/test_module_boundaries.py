import ast
from importlib.util import resolve_name
from pathlib import Path


def test_business_modules_do_not_import_each_other_or_storage():
    root = Path(__file__).resolve().parents[2] / "src" / "baseline"
    modules = {"ingest", "extract", "resolve", "cases", "discovery", "retrieval", "review", "store"}
    forbidden = modules | {"services", "api", "cli", "mcp_server"}
    violations = []
    for name in modules - {"store"}:
        for path in (root / name).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    package = ".".join(("baseline", *path.relative_to(root).parts[:-1]))
                    module = (
                        resolve_name("." * node.level + (node.module or ""), package)
                        if node.level else node.module or ""
                    )
                    imports = [module]
                    if module == "baseline":
                        imports += [f"baseline.{alias.name}" for alias in node.names]
                else:
                    continue
                for imported in imports:
                    parts = imported.split(".")
                    if len(parts) > 1 and parts[0] == "baseline":
                        target = parts[1]
                        if target in forbidden and target != name:
                            violations.append(f"{path.relative_to(root)}:{node.lineno}: {imported}")
    assert not violations, "Business modules must communicate via domain contracts:\n" + "\n".join(violations)
