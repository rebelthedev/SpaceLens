"""Preferências do usuário, salvas entre uma execução e outra.

QSettings guarda os valores no lugar certo de cada sistema:
registro do Windows ou ~/.config/SpaceLens no Linux.
(Gravar preferências é a única escrita que o SpaceLens faz — e é nas
configurações do próprio app, nunca nos arquivos analisados.)
"""

from PySide6.QtCore import QSettings

# Opções oferecidas na tela (valor salvo -> texto).
OLD_FILE_YEARS = (1, 2, 3, 5)
DUPLICATE_MIN_MB = (1, 10, 100)
LARGE_FILE_MIN_MB = (50, 100, 500, 1024)


class Preferences:
    def __init__(self) -> None:
        # Sem argumentos: usa o nome/organização definidos no QApplication.
        self._settings = QSettings()

    def _get(self, key: str, default: bool) -> bool:
        return self._settings.value(key, default, type=bool)

    def _get_choice(self, key: str, default: int, allowed: tuple[int, ...]) -> int:
        try:
            value = int(self._settings.value(key, default))
        except (TypeError, ValueError):
            return default
        return value if value in allowed else default

    @property
    def animations_enabled(self) -> bool:
        return self._get("interface/animations", True)

    @animations_enabled.setter
    def animations_enabled(self, value: bool) -> None:
        self._settings.setValue("interface/animations", value)

    @property
    def include_hidden_files(self) -> bool:
        """Aplicada pelo scanner no início de cada análise."""
        return self._get("analysis/include_hidden", False)

    @include_hidden_files.setter
    def include_hidden_files(self, value: bool) -> None:
        self._settings.setValue("analysis/include_hidden", value)

    @property
    def last_folder(self) -> str:
        """Última pasta analisada: o seletor de pastas abre nela."""
        return self._settings.value("analysis/last_folder", "", type=str)

    @last_folder.setter
    def last_folder(self, value: str) -> None:
        self._settings.setValue("analysis/last_folder", value)

    # ---- diagnóstico ---------------------------------------------------------
    @property
    def old_file_years(self) -> int:
        """Arquivos sem modificação há mais deste número de anos são listados como antigos."""
        return self._get_choice("diagnosis/old_years", 2, OLD_FILE_YEARS)

    @old_file_years.setter
    def old_file_years(self, value: int) -> None:
        if value not in OLD_FILE_YEARS:
            raise ValueError(f"Valor não suportado: {value}")
        self._settings.setValue("diagnosis/old_years", int(value))

    @property
    def duplicate_min_mb(self) -> int:
        """Arquivos menores que isto não são comparados (evita calcular hash de milhares de pequenos)."""
        return self._get_choice("diagnosis/duplicate_min_mb", 1, DUPLICATE_MIN_MB)

    @duplicate_min_mb.setter
    def duplicate_min_mb(self, value: int) -> None:
        if value not in DUPLICATE_MIN_MB:
            raise ValueError(f"Valor não suportado: {value}")
        self._settings.setValue("diagnosis/duplicate_min_mb", int(value))

    @property
    def large_file_min_mb(self) -> int:
        return self._get_choice("diagnosis/large_min_mb", 100, LARGE_FILE_MIN_MB)

    @large_file_min_mb.setter
    def large_file_min_mb(self, value: int) -> None:
        if value not in LARGE_FILE_MIN_MB:
            raise ValueError(f"Valor não suportado: {value}")
        self._settings.setValue("diagnosis/large_min_mb", int(value))

    @property
    def check_integrity(self) -> bool:
        """Verificar a integridade dos formatos suportados (lê o conteúdo; mais lento)."""
        return self._get("diagnosis/check_integrity", True)

    @check_integrity.setter
    def check_integrity(self, value: bool) -> None:
        self._settings.setValue("diagnosis/check_integrity", bool(value))

    def sync(self) -> None:
        """Grava imediatamente no disco/registro (o Qt também grava sozinho ao sair)."""
        self._settings.sync()
