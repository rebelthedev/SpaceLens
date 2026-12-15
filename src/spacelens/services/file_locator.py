"""Abrir a localização de um item no gerenciador de arquivos do sistema.

Somente leitura: estas funções apenas pedem ao Explorador de Arquivos (ou
ao gerenciador do Linux) para MOSTRAR um caminho. Nada é criado, movido,
renomeado ou apagado.

- Pasta  → abre a própria pasta.
- Arquivo → abre a pasta que o contém com o arquivo selecionado
  (`explorer /select,`). No Linux, abre a pasta que o contém.

Antes de abrir, o caminho é conferido: se não existe mais ou não pode ser
acessado, nada é aberto e `LocationUnavailable` explica o motivo. Assim
nunca abrimos um caminho fictício nem caímos em outra pasta sem avisar.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable

_IS_WINDOWS = os.name == "nt"


class LocationUnavailable(Exception):
    """O caminho não existe mais, não pode ser acessado ou não é válido."""


@dataclass(frozen=True)
class RevealAction:
    """O que foi pedido ao sistema (útil para testes e mensagens)."""

    kind: str          # "open_folder" ou "select_file"
    path: str          # caminho conferido
    command: list[str]


def command_line(command: list[str]) -> str | list[str]:
    """No Windows, o Explorador lê a própria linha de comando de um jeito especial:
    `/select,"C:\\pasta com espaço\\a.txt"` só funciona com as aspas NESSA posição.
    Caminhos do Windows não podem conter aspas, então montar o texto é seguro.
    """
    if _IS_WINDOWS and command and command[0] == "explorer.exe":
        arg = command[1]
        if arg.startswith("/select,"):
            return f'explorer.exe /select,"{arg[len("/select,"):]}"'
        return f'explorer.exe "{arg}"'
    return command


def _default_launcher(command: list[str]) -> None:
    # Popen não espera o Explorador fechar; sem shell, nada é interpretado.
    subprocess.Popen(command_line(command), close_fds=True)   # noqa: S603


# Substituível nos testes: recebe a lista do comando e não devolve nada.
launcher: Callable[[list[str]], None] = _default_launcher


def check_location(path: str) -> tuple[str, bool]:
    """Confere `path` e devolve (caminho absoluto normalizado, é_pasta).

    Lança LocationUnavailable se o caminho estiver vazio, não existir ou
    não puder ser lido (ex.: sem permissão ou unidade desconectada).
    """
    if not path or not str(path).strip():
        raise LocationUnavailable("Nenhum caminho foi informado.")
    full = os.path.normpath(os.path.abspath(str(path)))
    try:
        st = os.stat(full)
    except FileNotFoundError:
        raise LocationUnavailable(f"O item não existe mais: {full}") from None
    except PermissionError:
        raise LocationUnavailable(f"Sem permissão para acessar: {full}") from None
    except OSError as error:
        raise LocationUnavailable(f"Não foi possível acessar {full}: {error.strerror or error}") from None
    return full, stat.S_ISDIR(st.st_mode)


def build_command(path: str, is_dir: bool) -> RevealAction:
    """Monta o comando certo para o sistema atual (sem executar nada)."""
    if _IS_WINDOWS:
        if is_dir:
            return RevealAction("open_folder", path, ["explorer.exe", path])
        # O Explorador interpreta "/select," + caminho como um único argumento.
        return RevealAction("select_file", path, ["explorer.exe", f"/select,{path}"])
    if sys.platform == "darwin":
        return RevealAction("open_folder" if is_dir else "select_file", path,
                            ["open", path] if is_dir else ["open", "-R", path])
    folder = path if is_dir else os.path.dirname(path)
    return RevealAction("open_folder" if is_dir else "select_file", path, ["xdg-open", folder])


def reveal(path: str) -> RevealAction:
    """Mostra `path` no gerenciador de arquivos. Pasta: abre; arquivo: seleciona.

    Lança LocationUnavailable quando o caminho não pode ser mostrado.
    """
    full, is_dir = check_location(path)
    action = build_command(full, is_dir)
    try:
        launcher(action.command)
    except OSError as error:
        raise LocationUnavailable(f"Não foi possível abrir o gerenciador de arquivos: {error}") from None
    return action


def open_containing_folder(path: str) -> RevealAction:
    """Abre a pasta que contém `path` (para itens agrupados que não são um arquivo real)."""
    full = os.path.normpath(os.path.abspath(str(path))) if path else ""
    folder = full if full and os.path.isdir(full) else os.path.dirname(full)
    full_folder, is_dir = check_location(folder)
    if not is_dir:
        raise LocationUnavailable(f"Não é uma pasta: {full_folder}")
    action = build_command(full_folder, True)
    try:
        launcher(action.command)
    except OSError as error:
        raise LocationUnavailable(f"Não foi possível abrir o gerenciador de arquivos: {error}") from None
    return action
