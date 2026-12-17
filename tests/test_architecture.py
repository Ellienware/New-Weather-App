"""Structural rules, checked statically from the source (fast, no imports):
layering, no import cycles, where third-party libraries may be used, and no
unfinished code or machine-specific paths."""

import ast
import re
import unittest
from collections import defaultdict
from pathlib import Path

# Deliberately not importing fixtures (or the package): a real import cycle would
# break those imports, and this test must still run and name the cycle.
PROJECT_DIR = Path(__file__).resolve().parent.parent
PACKAGE = "weather_dashboard"
PACKAGE_DIR = PROJECT_DIR / PACKAGE

# Which top-level parts of the package each part may import (besides itself).
ALLOWED = {
    "config": set(),
    "errors": set(),
    "logging_config": set(),
    "utils": set(),
    "models": {"errors"},  # CityWeather carries the WeatherError of a failed load
    "services": {"config", "errors", "models", "utils"},
    "presentation": {"config", "models", "utils"},
    "controllers": {"config", "errors", "models", "services", "utils"},
    "theme": set(),
    "components": {"config", "errors", "models", "presentation", "theme", "utils"},
    "dashboard": {"components", "config", "controllers", "errors", "models", "presentation",
                  "services", "theme", "utils"},
}
# Third-party libraries and the only places allowed to use them.
LIBRARY_HOMES = {
    "requests": {"services.http_client"},
    "flet": {"theme", "components", "dashboard", "services.preferences"},
    # Only ever imported lazily (inside a function), when the user asks for their location.
    "flet_geolocator": set(),
}


def module_name(path: Path) -> str:
    rel = path.relative_to(PACKAGE_DIR).with_suffix("")
    parts = [p for p in rel.parts if p != "__init__"]
    return ".".join(parts)  # "" for the package itself


def part_of(module: str) -> str:
    return module.split(".")[0]


def _submodules(target: str, names: list[ast.alias]) -> set[str]:
    """`from pkg import a, b`: the names that are modules of pkg (for the graph)."""
    found = set()
    for alias in names:
        candidate = ".".join(p for p in (target, alias.name) if p)
        rel = Path(*candidate.split("."))
        if (PACKAGE_DIR / rel).with_suffix(".py").is_file() or (PACKAGE_DIR / rel / "__init__.py").is_file():
            found.add(candidate)
    return found


def imports_of(path: Path) -> tuple[set[str], set[str]]:
    """(internal modules, third-party top-level names) imported at module level."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    me = module_name(path)
    is_package = path.name == "__init__.py"
    base = me.split(".") if is_package else me.split(".")[:-1]
    internal, external = set(), set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name
                if name.startswith(PACKAGE + "."):
                    internal.add(name[len(PACKAGE) + 1:])
                else:
                    external.add(name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                anchor = base[: len(base) - (node.level - 1)] if node.level > 1 else base
                target = ".".join([p for p in anchor if p] + ([node.module] if node.module else []))
                internal.add(target)
                internal.update(_submodules(target, node.names))
            elif node.module and node.module.startswith(PACKAGE):
                target = node.module[len(PACKAGE) + 1:]
                internal.add(target)
                internal.update(_submodules(target, node.names))
            elif node.module:
                external.add(node.module.split(".")[0])
    return internal, external


def all_modules() -> dict[str, Path]:
    return {module_name(p): p for p in PACKAGE_DIR.rglob("*.py")}


class LayeringTests(unittest.TestCase):
    def test_every_part_has_a_rule(self):
        parts = {part_of(m) for m in all_modules() if m}
        self.assertEqual(parts - set(ALLOWED), set())

    def test_parts_only_import_what_their_layer_allows(self):
        for module, path in all_modules().items():
            if not module:
                continue
            internal, _ = imports_of(path)
            me = part_of(module)
            for dep in internal:
                with self.subTest(module=module, imports=dep):
                    self.assertTrue(
                        part_of(dep) == me or part_of(dep) in ALLOWED[me],
                        f"{module} may not import {dep}",
                    )

    def test_there_are_no_import_cycles(self):
        modules = all_modules()
        graph = defaultdict(set)
        for module, path in modules.items():
            for dep in imports_of(path)[0]:
                if dep in modules and dep != module:
                    graph[module].add(dep)
                elif dep == "" and module:
                    graph[module].add("")  # the package __init__ itself
        visiting, done = set(), set()

        def visit(node, trail):
            if node in visiting:
                self.fail("import cycle: " + " -> ".join(trail + [node]))
            if node in done:
                return
            visiting.add(node)
            for dep in sorted(graph[node]):
                visit(dep, trail + [node])
            visiting.discard(node)
            done.add(node)

        for module in sorted(modules):
            visit(module, [])

    def test_third_party_libraries_stay_in_their_homes(self):
        for module, path in all_modules().items():
            _, external = imports_of(path)
            for library, homes in LIBRARY_HOMES.items():
                if library in external:
                    with self.subTest(module=module, library=library):
                        self.assertTrue(
                            module in homes or part_of(module) in homes,
                            f"{module} imports {library}",
                        )


class HygieneTests(unittest.TestCase):
    SOURCES = sorted([*PACKAGE_DIR.rglob("*.py"), PROJECT_DIR / "main.py"])

    def test_no_unfinished_code(self):
        pattern = re.compile(r"\b(TODO|FIXME|XXX)\b|NotImplementedError|^\s*\.\.\.\s*$", re.MULTILINE)
        for path in self.SOURCES:
            text = path.read_text(encoding="utf-8")
            # Protocol method stubs ("def f(...) -> T: ...") are allowed; bare "..." lines are not.
            for match in pattern.finditer(text):
                with self.subTest(file=str(path.relative_to(PROJECT_DIR)), found=match.group(0).strip()):
                    self.fail("unfinished code")

    def test_no_machine_specific_paths(self):
        pattern = re.compile(r"""["'](/home/|/Users/|/tmp/|[A-Za-z]:\\\\)""")
        for path in self.SOURCES:
            with self.subTest(file=str(path.relative_to(PROJECT_DIR))):
                self.assertIsNone(pattern.search(path.read_text(encoding="utf-8")))

    def test_no_bare_except(self):
        for path in self.SOURCES:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    with self.subTest(file=str(path.relative_to(PROJECT_DIR)), line=node.lineno):
                        self.assertIsNotNone(node.type, "bare except")


if __name__ == "__main__":
    unittest.main()
