"""Estruturas de dados do diagnóstico de armazenamento.

Cada achado (`Finding`) diz POR QUE foi sinalizado e com que tipo de
evidência:

- CONFIRMADO: o critério foi verificado de forma objetiva (ex.: conteúdo
  idêntico por SHA-256, falha de CRC, arquivo dentro da pasta temporária).
  Não significa que o arquivo pode ser apagado — só que o critério é fato.
- SUSPEITA: indício por nome, extensão ou estrutura parcial.
- INCONCLUSIVO: não foi possível verificar (erro de leitura, arquivo que
  mudou durante a verificação, formato protegido por senha...).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Category(str, Enum):
    LARGE = "large"
    DUPLICATE = "duplicate"
    TEMPORARY = "temporary"
    OLD = "old"
    CACHE = "cache"
    INTEGRITY = "integrity"


CATEGORY_LABELS = {
    Category.LARGE: "Grande",
    Category.DUPLICATE: "Duplicado",
    Category.TEMPORARY: "Temporário",
    Category.OLD: "Antigo",
    Category.CACHE: "Cache",
    Category.INTEGRITY: "Possivelmente corrompido",
}


class Evidence(str, Enum):
    CONFIRMED = "confirmed"
    SUSPECTED = "suspected"
    INCONCLUSIVE = "inconclusive"


EVIDENCE_LABELS = {
    Evidence.CONFIRMED: "Confirmado",
    Evidence.SUSPECTED: "Suspeita",
    Evidence.INCONCLUSIVE: "Inconclusivo",
}


@dataclass(frozen=True, slots=True)
class Finding:
    path: str
    name: str
    size: int
    category: Category
    evidence: Evidence
    reason: str
    recoverable: int = 0          # bytes que entram na ESTIMATIVA (0 = não entra)
    is_dir: bool = False          # achados agregados por pasta (caches, temporários)
    modified: float | None = None  # data de modificação (segundos desde 1970)
    group: int | None = None      # grupo de duplicados
    file_count: int = 1           # arquivos somados (para achados de pasta)


@dataclass
class DuplicateGroup:
    id: int
    size: int
    digest: str            # SHA-256 do conteúdo
    paths: list[str]

    @property
    def extra_bytes(self) -> int:
        """Espaço ocupado pelas cópias além da primeira."""
        return self.size * (len(self.paths) - 1)


@dataclass
class DiagnosisReport:
    root: str
    findings: list[Finding] = field(default_factory=list)
    duplicate_groups: list[DuplicateGroup] = field(default_factory=list)
    files_examined: int = 0
    folders_examined: int = 0
    bytes_examined: int = 0
    hashed_files: int = 0          # arquivos lidos para calcular hash (nesta execução)
    hash_cache_hits: int = 0       # hashes reaproveitados de uma execução anterior
    integrity_checked: int = 0     # arquivos de formato suportado verificados
    integrity_ok: int = 0
    integrity_not_verified: int = 0  # formato suportado, mas acima dos limites de leitura
    read_errors: int = 0
    skipped_hidden: int = 0
    skipped_links: int = 0
    skipped_cloud: int = 0       # só na nuvem: não lidos para não forçar download
    duration: float = 0.0

    @property
    def recoverable_estimate(self) -> int:
        """ESTIMATIVA (não garantia) do espaço que poderia ser liberado.

        Soma apenas: cópias duplicadas além da primeira, pastas temporárias
        e caches identificados com evidência confirmada. Arquivos grandes,
        antigos ou possivelmente corrompidos nunca entram.
        """
        return sum(f.recoverable for f in self.findings)

    def by_category(self, category: Category) -> list[Finding]:
        return [f for f in self.findings if f.category == category]

    def counts(self) -> dict[Category, int]:
        result = {c: 0 for c in Category}
        for finding in self.findings:
            result[finding.category] += 1
        return result
