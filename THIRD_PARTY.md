# Componentes externos

O código do Grabby usa a licença MIT (`LICENSE`). Os componentes abaixo mantêm as próprias licenças.

## Programas na pasta `bin/`

São executáveis separados, sem modificação, chamados pelo Grabby. URLs, versões e SHA-256 ficam em `engines.lock.json` e `bin/manifest.json`; os textos das licenças acompanham os arquivos em `bin/`.

| Programa | Licença | Código-fonte da versão incluída |
|---|---|---|
| yt-dlp 2026.12.12 | Unlicense; o executável para Windows contém componentes GPLv3+ | https://github.com/yt-dlp/yt-dlp/tree/2026.12.12 |
| FFmpeg e FFprobe 9.1 (build Essentials de Gyan) | GPLv3 | https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz e https://www.gyan.dev/ffmpeg/builds/ |
| Deno 2.9.9 | MIT | https://github.com/denoland/deno/tree/v2.9.9 |

Quem redistribuir o pacote com esses programas deve manter as licenças e o acesso ao código-fonte correspondente.

## Bibliotecas e recursos

- pywebview: BSD-3-Clause, https://github.com/r0x0r/pywebview
- pythonnet: MIT, https://github.com/pythonnet/pythonnet
- psutil: BSD-3-Clause, https://github.com/giampaolo/psutil
- Pillow: HPND; avisos em `licenses/Pillow-LICENSE.txt` (no pacote, `_internal/licenses/`). https://python-pillow.org/
- PyInstaller: GPL-2.0 com exceção para os programas empacotados, https://pyinstaller.org/
- Manrope: SIL Open Font License 1.1, `ui/Manrope-LICENSE.txt`
- Ícones de plataformas: Simple Icons 11.15.0, CC0 (`licenses/Simple-Icons-CC0.txt`); Streamable usa o favicon do site oficial. As marcas pertencem aos seus titulares, e o Grabby não é afiliado a elas.
