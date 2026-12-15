"""Diagnóstico de armazenamento: o que ocupa espaço e o que merece atenção.

Não é um limpador. Ele só LÊ e aponta, com o motivo e o tipo de evidência
de cada achado; o que fazer com cada arquivo é decisão do usuário, fora
do SpaceLens.

- `models.py`: achados, evidência (confirmado, suspeita, inconclusivo) e relatório.
- `rules.py`: pastas protegidas, pastas temporárias, caches conhecidos e nomes típicos.
- `duplicates.py`: duplicados por tamanho → hash parcial → SHA-256 (com cache).
- `integrity.py`: verificações confiáveis por formato (ZIP, GZIP, PNG, JPEG, PDF).
- `engine.py`: uma passada pelas pastas + as verificações, com progresso e cancelamento.

Nada aqui importa PySide6: tudo pode ser testado sem interface.
"""

from spacelens.core.diagnosis.duplicates import HashCache
from spacelens.core.diagnosis.engine import (
    DiagnosisCancelled,
    DiagnosisOptions,
    DiagnosisProgress,
    run_diagnosis,
)
from spacelens.core.diagnosis.models import (
    CATEGORY_LABELS,
    EVIDENCE_LABELS,
    Category,
    DiagnosisReport,
    DuplicateGroup,
    Evidence,
    Finding,
)

__all__ = [
    "CATEGORY_LABELS", "EVIDENCE_LABELS", "Category", "DiagnosisCancelled", "DiagnosisOptions",
    "DiagnosisProgress", "DiagnosisReport", "DuplicateGroup", "Evidence", "Finding", "HashCache", "run_diagnosis",
]
