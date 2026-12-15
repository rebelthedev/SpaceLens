"""Roda o diagnóstico (núcleo sem Qt) numa QThread.

Como o `ScanWorker`, nunca toca em widgets: só emite sinais. O cache de
hashes vive fora do worker (na janela), então um segundo diagnóstico da
mesma pasta não relê arquivos que não mudaram.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QThread, Signal

from spacelens.core.diagnosis import DiagnosisCancelled, DiagnosisOptions, HashCache, run_diagnosis
from spacelens.core.scanner import InvalidScanPath

MB = 1024 * 1024


def options_from_preferences(preferences) -> DiagnosisOptions:
    """Traduz as preferências salvas em opções do diagnóstico."""
    return DiagnosisOptions(
        include_hidden=preferences.include_hidden_files,
        large_min_size=preferences.large_file_min_mb * MB,
        old_days=preferences.old_file_years * 365,
        duplicate_min_size=preferences.duplicate_min_mb * MB,
        check_integrity=preferences.check_integrity,
    )


class DiagnosisWorker(QThread):
    progress = Signal(object)    # DiagnosisProgress
    succeeded = Signal(object)   # DiagnosisReport
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, path: str, options: DiagnosisOptions, hash_cache: HashCache | None = None,
                 parent=None) -> None:
        super().__init__(parent)
        self.path = path
        self.options = options
        self.hash_cache = hash_cache
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancel_requested(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> None:
        try:
            report = run_diagnosis(self.path, self.options, self.progress.emit, self._cancel.is_set,
                                   self.hash_cache)
        except DiagnosisCancelled:
            self.cancelled.emit()
        except InvalidScanPath as error:
            self.failed.emit(str(error))
        except Exception as error:  # noqa: BLE001 — nenhum erro pode derrubar o app
            self.failed.emit(f"Erro inesperado durante o diagnóstico: {error}")
        else:
            self.succeeded.emit(report)
