# Desenvolvimento

O Grabby usa Python, pywebview e WebView2, com a interface em HTML, CSS e JavaScript.

Requer Windows x64 e Python 3.11 ou superior.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r build-tools.lock
.\.venv\Scripts\python.exe -m pip install --no-build-isolation --require-hashes -r requirements.lock
.\.venv\Scripts\python.exe scripts/install_engines.py
.\.venv\Scripts\python.exe main.py
```

Testes: `python -m unittest discover -s tests -v`. Os scripts `scripts/verify_*` fazem verificações de interface e exigem Playwright.

## Gerar o pacote

```powershell
.\build.ps1
```

Cria um ambiente limpo, instala dependências e motores conferindo os hashes, roda os testes e gera em `build/release/` o ZIP de distribuição e seu `.sha256`. Também atualiza a cópia de uso em `dist/Grabby`, preservando os dados dela.

- `-SkipEngineDownload`: usa os motores já presentes em `bin/`, se corresponderem ao lock.
- `-StageOnly`: gera o ZIP sem alterar `dist/Grabby`.

Publique sempre o ZIP de `build/release/`, nunca a pasta `dist/Grabby`, que guarda histórico pessoal. Se o PowerShell bloquear o script, use `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build.ps1`.

## Publicar uma versão

1. Aumente o número em `grabby/__init__.py` (formato `1.2.3`).
2. Rode `.\build.ps1`.
3. Crie uma Release com a tag `v1.2.3` e anexe o ZIP e o `.sha256` de `build/release/`, sem renomear. O atualizador depende desses nomes.

A versão do app fica em `grabby/__init__.py`; as dos motores, em `engines.lock.json`. O catálogo de plataformas é `ui/platforms.json`; após editá-lo, execute `scripts/sync_platforms.py`.

## Estrutura

- `main.py`: janela e ponte com a interface
- `grabby/app.py`: fila de downloads e operações usadas pela interface
- `grabby/core.py`: configurações, opções e linha de comando do yt-dlp
- `grabby/updater.py` e `network.py`: atualização do app e acesso HTTPS
- `grabby/media.py`, `images.py` e `image_worker.py`: ferramentas locais
- `grabby/history.py`: histórico
- `grabby/startup.py`, `window.py`, `web_security.py` e `drop.py`: integração com o Windows e o WebView2
- `ui/`: interface em HTML, CSS e JavaScript
- `scripts/` e `tests/`: build, verificações e testes
- `bin/`: motores, baixados pelo build
- `brand/`, `docs/` e `licenses/`: logo, documentação e licenças

As imagens do README saem da própria interface: após mudar o visual, rode `python scripts/readme_images.py`.

## Segurança

A interface não abre servidor e bloqueia navegação externa e recursos de rede na janela que acessa o Python. Dependências e motores são fixados por hash. Arquivos locais só são lidos em formatos de mídia permitidos, e imagens são abertas em um processo separado com limite de memória e tempo (isso não é uma sandbox).
