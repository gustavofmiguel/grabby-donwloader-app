# Grabby - Downloader de áudios e vídeos
Quando editava vídeos e criava conteúdo, sempre **esbarrava no mesmo problema:** para baixar um vídeo, extrair um áudio ou diminuir uma imagem, precisava entrar em sites suspeitos, cheios de anúncios ou pagar algum plano.

Percebi que isso não acontecia só comigo. É um problema comum para quem trabalha com edição/criação de conteúdo, ou só quer baixar um vídeo/áudio legal, Então criei um app que reúne tudo isso, roda no próprio computador e não pede conta. Como ele pode ajudar mais pessoas, resolvi deixá-lo aberto e gratuito aqui no GitHub.

<p align="center">
  <img src="docs/capa.png" alt="Grabby: cole o link, fique com o vídeo. Tela principal do aplicativo.">
</p>

<p align="center">
  <a href="https://github.com/gustavofmiguel/grabby-donwloader-app/releases/latest"><img src="docs/botao-baixar.png" alt="Baixar para Windows" width="260"></a>
</p>

<p align="center">
  Grátis, para Windows 10 e 11 (64 bits). Não precisa instalar nem criar conta.
</p>

## Como funciona

<table>
  <tr>
    <td width="33%"><img src="docs/passo-1.png" alt="Campo do Grabby com um link do YouTube colado"></td>
    <td width="33%"><img src="docs/passo-2.png" alt="Opções de vídeo, áudio, resolução e formato"></td>
    <td width="33%"><img src="docs/passo-3.png" alt="Barra de progresso de um download em 64%"></td>
  </tr>
  <tr>
    <td valign="top"><b>1. Cole o link</b><br>YouTube, Instagram, TikTok, Facebook, X, Twitch e outros sites.</td>
    <td valign="top"><b>2. Escolha</b><br>Vídeo ou só o áudio, na resolução e no formato que quiser.</td>
    <td valign="top"><b>3. Baixe</b><br>O arquivo fica salvo no seu computador.</td>
  </tr>
</table>

## Comece a usar

1. [**Baixe o Grabby**](https://github.com/gustavofmiguel/grabby-donwloader-app/releases/latest): escolha o arquivo `Grabby-…-windows-x64.zip`.
2. Clique com o botão direito no ZIP e escolha **Extrair tudo**.
3. Abra a pasta extraída e dê dois cliques em **Grabby.exe**.

Já vem tudo incluído.

> [!NOTE]
> **O Windows mostrou um aviso azul?** Isso acontece porque o programa não tem assinatura digital paga. Se você baixou por esta página, clique em **Mais informações** e depois em **Executar assim mesmo**. Se quiser, [confira antes se o arquivo é o original](#perguntas-frequentes).

## O que dá para fazer

| Recurso | Detalhes |
|---|---|
| 🎬 **Baixar vídeos** | Em MP4, MKV ou WEBM, até 4K quando o site oferecer |
| 🎵 **Salvar só o áudio** | Em MP3 ou M4A, com capa e título |
| 📋 **Baixar vários de uma vez** | Cole até 200 links ou uma playlist inteira |
| 💬 **Incluir legendas** | Em português e inglês, quando existirem |
| 🌎 **Escolher o idioma** | Quando o vídeo tiver mais de uma faixa de áudio |
| 🕘 **Encontrar depois** | Histórico com busca, que você pode apagar quando quiser |

### Converta e reduza seus arquivos

Solte um vídeo, uma música ou uma imagem na aba **Ferramentas** para trocar o formato, diminuir o tamanho ou extrair o som. Tudo acontece no seu computador, e o arquivo original não é alterado.

<p align="center"><img src="docs/ferramentas.png" alt="Aba Ferramentas com as opções converter vídeo, extrair áudio e reduzir tamanho" width="820"></p>

### Deixe com a sua cara

Tema claro ou escuro, com cores, tamanho do texto e espaçamento ajustáveis.

<p align="center"><img src="docs/temas.png" alt="Grabby nos temas escuro e claro" width="820"></p>

### Atualize em um clique

O Grabby avisa quando sai uma versão nova, e você decide se quer baixar. Seus downloads, histórico e configurações são mantidos.

<p align="center"><img src="docs/atualizacoes.png" alt="Tela de atualizações com o aviso de nova versão disponível" width="820"></p>

## Sua privacidade

- **Sem conta e sem rastreamento.** O Grabby não coleta dados de uso.
- **Sem cookies** O app não usa cookies, senhas nem contas abertas.
- **Seus dados ficam com você.** Histórico e configurações são salvos só no seu computador.

O app usa a internet somente para baixar os links que você cola e para consultar, no GitHub, se há versões novas. O aviso ao abrir pode ser desligado em **Configurações → Atualizações**.

## Perguntas frequentes

<details>
<summary><b>Um site parou de funcionar. O que faço?</b></summary>
<br>

Os sites mudam com frequência. Abra **Configurações → Atualizações**, clique em **Verificar versão** no card **Motor de download** e atualize se houver uma versão nova.

</details>

<details>
<summary><b>Por que alguns vídeos não baixam?</b></summary>
<br>

O Grabby baixa somente conteúdo público. Vídeos privados, removidos ou que exigem login não funcionam. Se a mensagem disser que a combinação não está disponível, tente MKV ou outra resolução.

</details>

<details>
<summary><b>Como confiro se o arquivo é o original?</b></summary>
<br>

Abra o PowerShell na pasta do ZIP, rode o comando abaixo e compare o resultado com o conteúdo do arquivo `.sha256`, publicado na mesma página:

```powershell
Get-FileHash .\Grabby-*-windows-x64.zip -Algorithm SHA256
```

</details>

<details>
<summary><b>O Grabby não abre. E agora?</b></summary>
<br>

Confira se você extraiu a pasta inteira, e não só o `Grabby.exe`. O app também usa o Microsoft Edge WebView2, que normalmente já vem no Windows. Se ele faltar, o Grabby mostra um aviso com o link oficial para instalar.

</details>

<details>
<summary><b>Onde ficam meus arquivos e meu histórico?</b></summary>
<br>

Os vídeos vão para a pasta em **Salvar em**, que você pode alterar. As configurações e o histórico ficam em `config.json` e `history.json`, ao lado do programa, ou em `%LOCALAPPDATA%\Grabby` se essa pasta não permitir gravação. Para passar o app a alguém, envie o ZIP original, e não a sua pasta, porque ela contém o seu histórico.

</details>

<details>
<summary><b>Como removo o Grabby?</b></summary>
<br>

Feche o app e apague a pasta dele. Se os seus vídeos estiverem dentro dela, mova-os antes.

</details>

## Para quem programa

O código é aberto. Veja como rodar, testar e gerar o pacote em [docs/DESENVOLVIMENTO.md](docs/DESENVOLVIMENTO.md).

## Licença

[MIT](LICENSE). O Grabby usa yt-dlp, FFmpeg, Deno e outras bibliotecas, cada uma com [sua própria licença](THIRD_PARTY.md).

Baixe somente o que você tem direito de salvar, respeitando os direitos autorais e os termos de cada site.
