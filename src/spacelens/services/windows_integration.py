"""Identificação do SpaceLens no Windows (barra de tarefas).

Sem um AppUserModelID próprio, o Windows agrupa a janela sob o processo que
a abriu — ao rodar pelo Python, a barra de tarefas mostra o ícone do
Python em vez do SpaceLens. Definir o ID antes de criar janelas faz o
Windows tratar o app como ele mesmo (ícone e agrupamento corretos).

Somente leitura do ponto de vista dos seus arquivos: nada é gravado em
disco nem no registro; o ID vale apenas para o processo em execução.
"""

from __future__ import annotations

import os

APP_USER_MODEL_ID = "SpaceLens.SpaceLens.Desktop"


def set_app_user_model_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """Define o AppUserModelID do processo atual. Devolve True se aplicado."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        result = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app_id))
    except (AttributeError, OSError):
        return False
    return result == 0   # S_OK


def get_app_user_model_id() -> str | None:
    """Lê o ID do processo atual (usado nos testes)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        value = wintypes.LPWSTR()
        hr = ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(value))
        if hr != 0 or not value.value:
            return None
        text = value.value
        ctypes.windll.ole32.CoTaskMemFree(value)
        return text
    except (AttributeError, OSError):
        return None
