# SpaceLens

Aplicativo desktop **open source** para análise visual de armazenamento.
Ajuda você a descobrir o que está ocupando espaço no computador, analisando
pastas, arquivos e unidades de disco.

- Plataformas: **Windows 10/11** e **Linux**
- Tecnologias: **Python 3.11+**, **PySide6 (Qt 6)**, **pytest**

> **Status:** Etapa 1 — fundação. A janela abre, mas a análise de arquivos
> ainda não foi implementada.

---

## Instalação

Pré-requisito: Python 3.11 ou mais novo (`python --version`).

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
pip install -e .
```

> Se o PowerShell bloquear o `Activate.ps1`, rode uma vez:
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
>
> Com várias versões do Python instaladas, escolha uma explicitamente
> ao criar o ambiente, por exemplo: `py -3.12 -m venv .venv`
> (veja as versões disponíveis com `py -0p`).

### Linux (bash)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
pip install -e .
```

> Em algumas distribuições o Qt precisa de bibliotecas do sistema.
> No Ubuntu/Debian, se aparecer erro sobre o plugin "xcb":
> `sudo apt install libxcb-cursor0`

## Executar

Com o ambiente virtual ativado, qualquer uma das formas funciona:

```
spacelens
python -m spacelens
```

> **Dica:** no Windows, o comando `spacelens` abre só a janela, sem terminal,
> então mensagens de erro não aparecem. Se algo der errado, use
> `python -m spacelens`: os erros serão mostrados no terminal.

## Testar

```
pytest
```

Os testes usam o modo `offscreen` do Qt: nenhuma janela aparece na tela.

---

## Estrutura do projeto

```
SpaceLens/
├── src/spacelens/          ← o código do aplicativo (um "pacote" Python)
│   ├── __init__.py         ← nome e versão do app
│   ├── __main__.py         ← permite rodar com `python -m spacelens`
│   ├── main.py             ← ponto de entrada: cria o app e a janela
│   ├── ui/                 ← tudo que o usuário vê
│   │   └── main_window.py  ← a janela principal
│   ├── core/               ← lógica de análise (vazio por enquanto)
│   └── services/           ← acesso ao sistema operacional (vazio por enquanto)
├── tests/                  ← testes automáticos (pytest)
│   ├── conftest.py         ← configuração compartilhada dos testes
│   ├── test_structure.py   ← verifica pastas, arquivos e imports
│   └── test_main_window.py ← verifica que a janela e o app iniciam
├── assets/                 ← ícones e imagens (vazio por enquanto)
├── pyproject.toml          ← ficha técnica do projeto
├── requirements.txt        ← dependências para executar
├── requirements-dev.txt    ← dependências para desenvolver/testar
├── .gitignore              ← o que o Git deve ignorar
└── README.md               ← este arquivo
```

## Por que esta arquitetura?

O código é dividido em **três camadas**, cada uma com uma responsabilidade:

| Camada      | Responsabilidade                          | Pode usar Qt? |
|-------------|-------------------------------------------|---------------|
| `ui/`       | Mostrar coisas e receber cliques           | Sim           |
| `core/`     | Regras: calcular tamanhos, organizar dados | **Não**       |
| `services/` | Conversar com o sistema operacional        | Não           |

Vantagens:

- **Fácil de testar:** a lógica em `core/` pode ser testada sem abrir janelas.
- **Multiplataforma:** diferenças entre Windows e Linux ficam isoladas em
  `services/`; o resto do código não precisa saber em qual sistema roda.
- **Fácil de achar as coisas:** bug visual? `ui/`. Cálculo errado? `core/`.

### Por que a pasta `src/`?

Colocar o pacote dentro de `src/` evita um erro comum: os testes acabarem
importando o código "solto" da pasta em vez da versão instalada. Por isso
instalamos o projeto com `pip install -e .` (o `-e` significa *editável*:
o pip aponta para a sua pasta, então qualquer alteração no código vale na hora,
sem reinstalar).

## Como a aplicação inicia

1. Você digita `spacelens` (ou `python -m spacelens`).
2. O Python chama a função `main()` em `src/spacelens/main.py`.
3. `main()` cria o `QApplication` — o "motor" do Qt que cuida de eventos
   (cliques, teclado, redesenho da tela).
4. `main()` cria a `MainWindow` (de `ui/main_window.py`) e chama `show()`.
5. `app.exec()` inicia o **loop de eventos**: o programa fica esperando ações
   do usuário até a janela ser fechada. Então `main()` retorna o código de
   saída (0 = tudo certo).

## Como as dependências funcionam

- **Ambiente virtual (`.venv/`)**: uma cópia isolada do Python só para este
  projeto. Assim as bibliotecas do SpaceLens não se misturam com as de outros
  projetos do seu computador. Ela não vai para o Git — cada pessoa cria a sua.
- **`requirements.txt`**: lista o que o app precisa para rodar. Só o
  **PySide6-Essentials**, a parte do Qt com janelas, botões e textos
  (QtCore, QtGui, QtWidgets). O pacote `PySide6` completo também traria
  módulos grandes que não usamos (como o WebEngine, um navegador embutido),
  então ficamos só com o essencial.
- **`requirements-dev.txt`**: inclui o arquivo acima (`-r`) e adiciona o
  `pytest`, que só é necessário para quem desenvolve.
- **`pyproject.toml`**: descreve o projeto para o pip e cria o comando
  `spacelens`.

## Licença

MIT.
