"""Testes da estrutura do projeto: os pacotes existem e podem ser importados?"""

import ast
import importlib
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "module",
    [
        "spacelens", "spacelens.main", "spacelens.core", "spacelens.ui", "spacelens.services",
        "spacelens.core.models", "spacelens.core.treemap", "spacelens.core.formatting",
        "spacelens.services.storage", "spacelens.ui.main_window", "spacelens.ui.splash",
        "spacelens.core.scanner", "spacelens.ui.scan_worker",
    ],
)
def test_modules_are_importable(module):
    importlib.import_module(module)


def test_app_metadata():
    import spacelens

    assert spacelens.APP_NAME == "SpaceLens"
    assert spacelens.__version__


@pytest.mark.parametrize(
    "path", ["README.md", ".gitignore", "requirements.txt", "pyproject.toml", "assets"]
)
def test_project_files_exist(path):
    assert (PROJECT_ROOT / path).exists()


def _imported_modules(file: Path) -> set[str]:
    """Lista os módulos que um arquivo importa (ignora comentários e textos)."""
    tree = ast.parse(file.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


@pytest.mark.parametrize("package", ["core", "services"])
def test_logic_does_not_depend_on_qt(package):
    """Núcleo e serviços devem continuar independentes da interface gráfica."""
    package_dir = PROJECT_ROOT / "src" / "spacelens" / package
    for file in package_dir.rglob("*.py"):
        qt_imports = [m for m in _imported_modules(file) if m.split(".")[0] == "PySide6"]
        assert not qt_imports, f"{file} importa {qt_imports}"
