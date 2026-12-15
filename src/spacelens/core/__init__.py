"""Núcleo (core) — regras do negócio, sem interface gráfica.

- `scanner.py`: motor de análise (percorre pastas e soma tamanhos reais).
- `models.py`: estruturas de dados trocadas entre o núcleo e a interface.
- `treemap.py`: cálculo das posições dos blocos do treemap.
- `formatting.py`: textos legíveis para tamanhos, porcentagens e contagens.

Código deste pacote NÃO deve importar PySide6: assim ele pode ser
testado facilmente e reaproveitado sem a janela.
"""
