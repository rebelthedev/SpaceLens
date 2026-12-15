"""Permite executar o aplicativo com `python -m spacelens`.

Quando o Python recebe `-m spacelens`, ele procura este arquivo
dentro do pacote e o executa. Aqui apenas chamamos a função main().
"""

import sys

from spacelens.main import main

sys.exit(main())
