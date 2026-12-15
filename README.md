# SpaceLens

Aplicativo desktop **open source** para análise visual de armazenamento.
Ajuda você a descobrir o que está ocupando espaço no computador, analisando
pastas, arquivos e unidades de disco.

- Plataformas: **Windows 10/11** e **Linux**
- Tecnologias: **Python 3.11+**, **PySide6 (Qt 6)**, **pytest**

> **Status:** Etapa 3 — refinamento visual, animações, abrir no Explorador e
> **Diagnóstico** de armazenamento. Escolha uma pasta ou unidade, explore o
> resultado no treemap e veja o que pode estar sobrando, com o motivo de cada item.
> O SpaceLens é **somente leitura**: nunca apaga, move ou altera arquivos.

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

## Gerar o executável (Windows, build de desenvolvimento)

O [PyInstaller](https://pyinstaller.org) junta o Python, o Qt e o código do
SpaceLens num único arquivo `SpaceLens.exe`, que abre sem precisar do `.venv`.
Ele já vem no `requirements-dev.txt`. Com o ambiente virtual ativado:

```powershell
python scripts\build_exe.py
```

O script gera `build\version_info.txt` (nome do produto, versão e direitos que
aparecem em Propriedades → Detalhes e no Gerenciador de Tarefas) e chama o
PyInstaller com caminhos absolutos. O comando equivalente, à mão:

```powershell
pyinstaller --noconfirm --clean --onefile --windowed --name SpaceLens --icon "$PWD\assets\spacelens.ico" --version-file "$PWD\build\version_info.txt" --paths src --specpath build --workpath build --distpath dist src\spacelens\__main__.py
```

- `--onefile`: gera um arquivo só (`dist\SpaceLens.exe`).
- `--windowed`: abre só a janela, sem terminal.
- `--icon`: ícone do `.exe`. O caminho precisa ser completo (`$PWD\...`),
  porque o PyInstaller procura caminhos relativos a partir da pasta `build/`.
- `--paths src`: diz onde está o pacote `spacelens`.
- `build/` e `dist/` são gerados automaticamente e ficam fora do Git.

O ícone `assets/spacelens.ico` é gerado a partir do logotipo do app com
`python scripts\make_icon.py` (só é preciso repetir se o logotipo mudar).
Ele tem 10 tamanhos (16 a 256 px), para ficar nítido no Explorador, na barra de
tarefas e em telas com escala de 125% a 200%.

### Ícone e identidade no Windows

O mesmo logotipo aparece em quatro lugares, por caminhos diferentes:

| Onde                        | De onde vem                                                    |
|-----------------------------|----------------------------------------------------------------|
| Arquivo `.exe` no Explorador | `--icon assets\spacelens.ico` (recurso dentro do executável)   |
| Janela (canto superior)     | `QApplication.setWindowIcon(icons.app_icon())`                 |
| Barra de tarefas            | o mesmo ícone + um **AppUserModelID** próprio                  |
| Alt+Tab                     | o ícone da janela                                              |

O AppUserModelID (`SpaceLens.SpaceLens.Desktop`, definido em
`services/windows_integration.py` antes de criar o `QApplication`) faz o
Windows tratar o SpaceLens como um aplicativo próprio. Sem ele, quando o app é
aberto com `python -m spacelens`, a barra de tarefas agruparia a janela com o
Python e mostraria o ícone do Python.

> No modo `--onefile`, a cada abertura o app é descompactado numa pasta
> temporária (`_MEI...`), apagada ao fechar. Por isso aparecem dois processos
> `SpaceLens.exe` no Gerenciador de Tarefas e a splash leva ~3 s para
> aparecer. Trocando `--onefile` por `--onedir`, o resultado é uma pasta
> (`dist\SpaceLens\`) e a splash aparece em ~0,4 s.

---

## Estrutura do projeto

```
SpaceLens/
├── src/spacelens/          ← o código do aplicativo (um "pacote" Python)
│   ├── __init__.py         ← nome e versão do app
│   ├── __main__.py         ← permite rodar com `python -m spacelens`
│   ├── main.py             ← ponto de entrada: splash + carregamento + janela
│   ├── core/               ← lógica pura (sem Qt)
│   │   ├── scanner.py      ← motor de análise: percorre pastas e soma tamanhos reais
│   │   ├── categories.py   ← tipo de cada arquivo (vídeo, imagem...) para as cores do treemap
│   │   ├── diagnosis/      ← Diagnóstico (sem Qt): ver a seção "Como o Diagnóstico funciona"
│   │   ├── models.py       ← classes de dados: StorageNode, AnalysisResult, ScanIssue...
│   │   ├── treemap.py      ← cálculo das posições dos blocos do treemap
│   │   └── formatting.py   ← "1536" → "1,5 KB", porcentagens, milhares
│   ├── services/           ← contato com o sistema operacional (sem Qt)
│   │   ├── storage.py      ← lê o espaço real do disco do sistema
│   │   ├── file_locator.py ← confere caminhos e abre/seleciona no Explorador
│   │   └── windows_integration.py ← AppUserModelID (ícone certo na barra de tarefas)
│   └── ui/                 ← tudo que o usuário vê
│       ├── theme.py        ← cores, fontes e folha de estilo (QSS)
│       ├── icons.py        ← ícones e logotipo em SVG
│       ├── components.py   ← peças reutilizáveis: cards, botões, régua, chave...
│       ├── motion.py       ← animações (duração, curva, fade, interruptor global)
│       ├── locate.py       ← "Mostrar no Explorador", menus de contexto e cópia do caminho
│       ├── splash.py       ← tela de entrada animada
│       ├── sidebar.py      ← barra lateral com o menu
│       ├── treemap_view.py ← treemap interativo (desenho e mouse)
│       ├── preferences.py  ← preferências salvas entre execuções
│       ├── scan_worker.py  ← roda o scanner numa QThread e avisa a UI por sinais
│       ├── diagnosis_worker.py ← roda o diagnóstico numa QThread
│       ├── main_window.py  ← janela principal: junta todas as peças
│       └── pages/          ← uma página por item do menu
│           ├── home.py     ← Início
│           ├── analysis.py ← Análise (vazio / em andamento / resultado)
│           ├── charts.py   ← Gráficos
│           ├── diagnosis.py ← Diagnóstico (filtros, tabela, caminho completo)
│           ├── settings.py ← Configurações
│           └── about.py    ← Sobre
├── tests/                  ← testes automáticos (pytest)
│   ├── conftest.py         ← configuração e dados de teste compartilhados
│   ├── test_core.py        ← treemap, formatação e leitura do disco
│   ├── test_structure.py   ← pastas, arquivos, imports e camadas sem Qt
│   ├── test_main_window.py ← splash, navegação, estados, treemap, resize
│   ├── test_scanner.py     ← scanner com arquivos reais em pastas temporárias
│   ├── test_scan_integration.py ← fluxo completo: botão → análise → cards → treemap
│   ├── test_ui_motion.py   ← animações ligadas e desligadas, transições, categorias
│   ├── test_locate_and_icon.py ← abrir no Explorador, caminhos ausentes, ícone e .exe
│   ├── test_diagnosis.py   ← diagnóstico com arquivos reais (duplicados, integridade...)
│   └── test_diagnosis_ui.py ← página Diagnóstico: fluxo, filtros, cancelamento
├── scripts/
│   ├── make_icon.py        ← gera o ícone do .exe a partir do logotipo
│   └── build_exe.py        ← gera o SpaceLens.exe (ícone + informações de versão)
├── assets/                 ← arquivos que não são código (ícone do .exe)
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

1. Você abre o `SpaceLens.exe` (ou digita `spacelens` / `python -m spacelens`).
2. O Python chama a função `main()` em `src/spacelens/main.py`.
3. `main()` cria o `QApplication` — o "motor" do Qt que cuida de eventos
   (cliques, teclado, redesenho da tela) — e aplica o tema escuro.
4. A **Splash Screen** (`ui/splash.py`) aparece na hora: é uma janela
   separada e temporária. O logotipo surge com uma animação.
5. Quando o logotipo já está visível, a `MainWindow` é montada **uma página
   por vez**. A cada página pronta, a barra da splash avança com a etapa real
   ("Montando a tela inicial...", "Preparando os gráficos...").
6. O espaço do disco é lido (`services/storage.py`) e a splash mostra
   "Tudo pronto!".
7. Quando o carregamento e a animação terminam, a splash some com um fade e
   a janela principal aparece com outro. Não há espera artificial: o tempo
   total é o da animação de entrada (< 1 s) ou o do carregamento, o que for maior.
8. `app.exec()` mantém o **loop de eventos** rodando até a janela ser fechada.

## Como a interface está organizada

- **Barra lateral** (`sidebar.py`): logotipo e as 6 seções.
- **Cabeçalho**: título e subtítulo da seção atual.
- **Páginas** (`pages/`): trocadas com um fade discreto (pode ser desligado
  em Configurações → Animações da interface).
- **Barra de status**: indicador colorido (verde = pronto, cinza = trabalhando,
  âmbar = aviso, vermelho = erro), espaço livre e os botões Atualizar, Ajuda e
  Configurações.

### Direção visual e animações

A interface foi revisada com a metodologia **unslop**
([heydamir/unslop](https://github.com/heydamir/unslop), CC BY 4.0): auditoria
dos sinais de "interface genérica" e uma direção própria. Grafite neutro, **um**
acento verde-musgo, grade de 4 px, pesos de fonte 400–600, números e caminhos em
fonte monoespaçada e, como assinatura, uma **régua com marcações** sob cada
medida (como uma trena de agrimensor). Sem gradientes, brilhos ou emojis.

Animações (`ui/motion.py`), todas com Qt nativo (`QPropertyAnimation`,
`QVariantAnimation`), curtas (140–520 ms) e com a mesma curva de desaceleração:
troca de páginas, entrada dos cards, hover e clique dos botões, indicador da
barra lateral, régua de progresso, entrada dos blocos do treemap e zoom ao
entrar/sair de pastas, e a splash. **Configurações → Animações da interface**
desliga tudo de uma vez: cada componente passa a pular direto para o estado
final, sem perder nenhuma função.

## Abrir no Explorador

Em Gráficos (treemap), Análise e Diagnóstico, cada item pode ser aberto no
Explorador pelo botão do item, pelo painel de detalhes ou pelo clique direito:

- **Pasta** → abre a pasta. **Arquivo** → abre a pasta que o contém, com o
  arquivo selecionado (`explorer /select,"caminho"`).
- O caminho completo do item selecionado aparece no painel de detalhes e pode
  ser copiado.
- Antes de abrir, o caminho é conferido (`services/file_locator.py`). Se o item
  foi apagado ou está sem permissão, aparece um aviso no rodapé, e **nada** é
  aberto: nunca a pasta analisada ou outro lugar no lugar dele.
- Blocos agrupados ("N arquivos menores") não são um arquivo real: para eles a
  opção é abrir a pasta que os contém.

**Dados reais, nada inventado:** o espaço do disco é lido do sistema e todos
os números da análise vêm do scanner. Antes da primeira análise, as telas
mostram estados vazios.

## Como a análise funciona

1. **Iniciar análise** abre o seletor nativo de pastas (é possível escolher
   uma unidade inteira, como `C:\`). Cancelar o seletor não muda nada.
2. A `MainWindow` cria um `ScanWorker` (`ui/scan_worker.py`), uma `QThread`
   que chama `core.scanner.scan(...)`. A janela continua respondendo.
3. O scanner percorre as pastas com `os.scandir` (pilha explícita, sem
   recursão) e envia o progresso a cada ~0,1 s: pasta atual, arquivos,
   pastas, bytes e itens ignorados. A barra é **indeterminada** — o total não
   é conhecido de antemão, então nenhuma porcentagem é inventada.
4. **Cancelar** marca um `threading.Event`; o scanner confere esse sinal a
   cada pasta e a cada 256 itens, e para com segurança. Outra análise pode
   começar em seguida (o resultado anterior, se houver, é mantido).
5. No fim, o `AnalysisResult` alimenta a página Análise (cards, maiores
   arquivos e pastas, resumo dos erros) e o treemap em Gráficos.

**Segurança e confiabilidade**

- Somente leitura: o scanner só usa `os.scandir` e `stat`.
- Links simbólicos, junções do Windows e pontos de montagem **não são
  seguidos** (sem ciclos, sem sair da pasta escolhida). Atalhos do OneDrive
  continuam sendo analisados normalmente.
- Pastas sem permissão, arquivos que somem durante a análise e outros erros
  são registrados e a análise continua. O total de erros e uma amostra
  (até 500) aparecem no fim.
- Caminhos com mais de 260 caracteres funcionam no Windows (prefixo `\\?\`).
- Memória: cada pasta guarda todas as subpastas, mas só os 50 maiores
  arquivos; os demais viram um item "N arquivos menores" (os bytes continuam
  exatos).
- Tamanhos são os tamanhos lógicos dos arquivos (os mesmos da coluna
  "Tamanho" do Explorer), em base 1024.
- Arquivos ocultos só entram se a opção estiver ligada em Configurações.

## Como o Diagnóstico funciona

O Diagnóstico **aponta** o que pode estar sobrando; ele **não é um limpador**.
Não existe botão de apagar, mover ou "otimizar": o que fazer com cada item é
decisão do usuário, fora do SpaceLens.

Categorias (`core/diagnosis/`, sem Qt):

| Categoria                  | Critério                                                            |
|----------------------------|---------------------------------------------------------------------|
| Duplicado                  | mesmo tamanho → mesmo hash parcial → **mesmo SHA-256**               |
| Temporário                 | dentro de uma pasta temporária do sistema; ou nome típico (`.tmp`, `~$`, `.crdownload`, `.dmp`) |
| Cache                      | pastas de cache conhecidas (navegadores Chromium e Firefox, pip, npm, Yarn, `__pycache__`...) |
| Grande                     | acima do limite escolhido em Configurações                          |
| Antigo                     | sem modificação há mais de N anos (Configurações)                   |
| Possivelmente corrompido   | falha numa verificação **confiável** do formato                    |

Cada item tem um **tipo de evidência**:

- **Confirmado**: o critério foi verificado de forma objetiva (ex.: conteúdo
  idêntico por SHA-256, falha de CRC, arquivo dentro da pasta temporária).
  Isso não quer dizer que o item pode ser apagado, só que o critério é um fato.
- **Suspeita**: indício por nome, extensão ou estrutura parcial (ex.: JPEG sem
  o marcador final, cache reconhecido só pelo nome da pasta).
- **Inconclusivo**: não foi possível verificar (erro de leitura, arquivo que
  mudou durante a verificação, ZIP protegido por senha).

Detalhes que evitam falsos positivos e trabalho desnecessário:

- **Duplicados:** só arquivos de mesmo tamanho são comparados; hardlinks (o
  mesmo arquivo físico) não contam como cópia; o hash parcial (início e fim)
  descarta a maioria antes do SHA-256; um arquivo que muda durante a leitura
  vira *inconclusivo*. Os hashes ficam em cache durante a sessão: diagnosticar
  de novo não relê o que não mudou (tamanho e data iguais).
- **Integridade:** só ZIP (incluindo .docx, .xlsx, .jar, .apk...), GZIP, PNG,
  JPEG e PDF. Qualquer outro formato fica como *não verificado*, nunca como
  corrompido. Há limite por arquivo (256 MB) e total (2 GB) por diagnóstico.
- **Pastas do Windows** (`C:\Windows`, `Program Files`, `ProgramData`...)
  nunca são apontadas como temporárias, caches ou duplicados. A exceção é
  `C:\Windows\Temp`.
- **Arquivos só na nuvem** (OneDrive) não são lidos, para não forçar o download.
- A pasta `AppData`, onde ficam os caches, é oculta: os caches só aparecem com
  **Incluir arquivos ocultos** ligado.
- **Espaço possivelmente recuperável** é uma **estimativa, não uma garantia**:
  soma só as cópias extras de duplicados confirmados, os itens em pastas
  temporárias e os caches reconhecidos. Grandes, antigos e possivelmente
  corrompidos nunca entram na conta.

O diagnóstico roda numa `QThread` (`ui/diagnosis_worker.py`) com progresso e
cancelamento, numa única passada pelas pastas (`os.scandir` + `stat`).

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
  `pytest` e o `pyinstaller`, necessários só para quem desenvolve/empacota.
- **Sem dependências extras para a interface:** ícones são SVG desenhados pelo
  próprio Qt (módulo QtSvg, já incluído no PySide6-Essentials), e o treemap é
  calculado em Python puro (`core/treemap.py`).
- **`pyproject.toml`**: descreve o projeto para o pip e cria o comando
  `spacelens`.

## Licença

MIT.
