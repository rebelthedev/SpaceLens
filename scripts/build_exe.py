"""Gera o executável independente dist/SpaceLens.exe com ícone e metadados.

Uso (com o ambiente virtual ativado):  python scripts/build_exe.py

O que este script garante, além do comando básico do PyInstaller:
- `--icon` com o .ico de vários tamanhos (Explorador, atalho e barra de tarefas);
- um recurso de versão do Windows (Propriedades › Detalhes mostra nome,
  descrição, versão e direitos autorais do SpaceLens, não "python");
- caminhos ABSOLUTOS: o PyInstaller resolve caminhos relativos a partir da
  pasta do .spec (build/), o que já fez o ícone sumir antes.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from spacelens import APP_NAME, __version__  # noqa: E402

ICON = ROOT / "assets" / "spacelens.ico"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
VERSION_FILE = BUILD / "version_info.txt"


def version_tuple() -> tuple[int, int, int, int]:
    parts = [int(p) for p in __version__.split(".") if p.isdigit()]
    return tuple((parts + [0, 0, 0, 0])[:4])


def write_version_file() -> Path:
    v = version_tuple()
    text = f"""# Gerado por scripts/build_exe.py — não edite à mão.
VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([
      StringTable('041604B0', [
        StringStruct('CompanyName', 'SpaceLens (código aberto)'),
        StringStruct('FileDescription', '{APP_NAME} — análise visual de armazenamento'),
        StringStruct('FileVersion', '{__version__}'),
        StringStruct('InternalName', '{APP_NAME}'),
        StringStruct('LegalCopyright', 'Licença MIT'),
        StringStruct('OriginalFilename', '{APP_NAME}.exe'),
        StringStruct('ProductName', '{APP_NAME}'),
        StringStruct('ProductVersion', '{__version__}')])
    ]),
    VarFileInfo([VarStruct('Translation', [0x0416, 1200])])
  ]
)
"""
    BUILD.mkdir(exist_ok=True)
    VERSION_FILE.write_text(text, encoding="utf-8")
    return VERSION_FILE


def main() -> int:
    if not ICON.exists():
        print(f"Ícone não encontrado: {ICON}. Rode antes: python scripts/make_icon.py")
        return 1
    write_version_file()
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", APP_NAME,
        "--icon", str(ICON),
        "--version-file", str(VERSION_FILE),
        "--paths", str(ROOT / "src"),
        "--specpath", str(BUILD),
        "--workpath", str(BUILD),
        "--distpath", str(DIST),
        str(ROOT / "src" / "spacelens" / "__main__.py"),
    ]
    print(" ".join(command))
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
