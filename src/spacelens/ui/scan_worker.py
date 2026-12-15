"""Ponte entre o scanner (sem Qt) e a interface: roda a análise numa QThread.

O scanner trabalha numa thread separada, então a janela continua
respondendo. Ele nunca toca nos widgets: só emite SINAIS, que o Qt entrega
na thread da interface com segurança.
"""

import threading

from PySide6.QtCore import QThread, Signal

from spacelens.core.categories import dominant_categories
from spacelens.core.scanner import InvalidScanPath, ScanCancelled, ScanOptions, scan


class ScanWorker(QThread):
    progress = Signal(object)    # ScanProgress
    succeeded = Signal(object)   # AnalysisResult
    cancelled = Signal()
    failed = Signal(str)         # mensagem amigável

    def __init__(self, path: str, options: ScanOptions, parent=None) -> None:
        super().__init__(parent)
        self.path = path
        self.options = options
        self._cancel = threading.Event()

    def cancel(self) -> None:
        """Pede para parar. Seguro de chamar de qualquer thread, quantas vezes quiser."""
        self._cancel.set()

    @property
    def cancel_requested(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> None:
        try:
            result = scan(self.path, self.options, self.progress.emit, self._cancel.is_set)
            # Ainda em segundo plano: prepara as cores do treemap (tipo predominante).
            result.folder_categories = dominant_categories(result.root)
        except ScanCancelled:
            self.cancelled.emit()
        except InvalidScanPath as error:
            self.failed.emit(str(error))
        except Exception as error:  # noqa: BLE001 — nenhum erro pode derrubar o app
            self.failed.emit(f"Erro inesperado durante a análise: {error}")
        else:
            self.succeeded.emit(result)
