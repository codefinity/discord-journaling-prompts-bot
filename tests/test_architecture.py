"""The rules of the hexagonal design and of CQRS that are easiest to break (see docs/Architecture.md)."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
BOT = ROOT / "bot"

WRITE_PORTS = (
    "bot.core.ports.driven.prompt_repository",
    "bot.core.ports.driven.prompt_showings",
    "bot.core.ports.driven.prompt_reactions",
)
READ_PORTS = ("bot.core.ports.driven.prompt_reader",)


def imported_modules(path: Path) -> set[str]:
    modules = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules


def python_files(folder: Path) -> list[Path]:
    return sorted(folder.rglob("*.py"))


def imports_any(path: Path, packages: tuple[str, ...]) -> set[str]:
    """The modules the file imports from any of these packages (or modules)."""
    return {
        module
        for module in imported_modules(path)
        if any(module == package or module.startswith(f"{package}.") for package in packages)
    }


@pytest.mark.parametrize("path", python_files(BOT / "core"), ids=lambda p: str(p.relative_to(BOT)))
def test_the_core_imports_no_framework_or_database_driver(path):
    forbidden = ("discord", "sqlalchemy", "aiosqlite", "sqlite3", "fastapi", "starlette", "httpx", "uvicorn")
    assert imports_any(path, forbidden) == set()


@pytest.mark.parametrize("path", python_files(BOT / "adapters" / "driving"), ids=lambda p: str(p.relative_to(BOT)))
def test_driving_adapters_call_the_core_only_through_driving_ports(path):
    # Only main.py imports use case classes and driven adapters.
    assert imports_any(path, ("bot.core.use_cases", "bot.adapters.driven", "bot.core.ports.driven")) == set()


@pytest.mark.parametrize("path", python_files(BOT / "core" / "use_cases" / "queries"), ids=lambda p: p.parent.name)
def test_queries_never_use_the_write_side(path):
    assert imports_any(path, WRITE_PORTS) == set()


@pytest.mark.parametrize("path", python_files(BOT / "core" / "use_cases" / "commands"), ids=lambda p: p.parent.name)
def test_commands_never_use_the_read_side(path):
    assert imports_any(path, READ_PORTS) == set()


def test_the_write_side_uses_sqlalchemy_and_the_read_side_plain_sql():
    for path in python_files(BOT / "adapters" / "driven" / "sqlalchemy"):
        assert imports_any(path, ("aiosqlite", "sqlite3")) == set(), path
    for path in python_files(BOT / "adapters" / "driven" / "sqlite"):
        assert imports_any(path, ("sqlalchemy",)) == set(), path


def test_every_write_port_has_a_sqlalchemy_adapter_and_the_read_port_a_plain_sql_one():
    def implements(folder: Path, port_module: str) -> bool:
        return any(port_module in imported_modules(path) for path in python_files(folder))

    for port in WRITE_PORTS:
        assert implements(BOT / "adapters" / "driven" / "sqlalchemy", port), port
    for port in READ_PORTS:
        assert implements(BOT / "adapters" / "driven" / "sqlite", port), port
