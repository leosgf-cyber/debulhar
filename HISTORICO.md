# Histórico

## v1.0 · 16/12/2026

- Skill independente (Mac): motor de cenas embutido (`skill/motor.py`), sem dependência de outro projeto.
- Comando único `debulhar` com as etapas `checar`, `cenas`, `clipes`, `trilha`, `curar`, `mesclar` e `catalogo`.
- Catálogo HTML autocontido: clipe mudo em loop por cena (Blob por JS, toca no iPhone), legenda do ⚡, barra "Mesclar cenas" que renumera tudo sem deixar registro, Desfazer e Salvar HTML.
- `debulhar mesclar`: junta cenas nos dados (planos, descrições, seções, menções, panorama, frames e clipes) quando o detector partiu um plano contínuo.
- Regras de escrita: transição só quando conferida quadro a quadro; menção a cena sempre como "cena N"; correção sem rastro no entregável.
- `instalar.sh` (Homebrew, ambiente Python, modelo whisper large-v3-turbo) e testes: 11 unitários e 1 de ponta a ponta com vídeo sintético.
- Parâmetros: cortes em 2 limiares (0,30 e 0,10, mais pico relativo 3x acima de 0,05), medidor a 8 quadros/s em 160 px, clipes de 360 px a 15 quadros/s com CRF 34 e no máximo 4 s.

## v1.1 · 16/12/2026 · Windows

- `instalar.ps1`: winget (Git, Python, ffmpeg, yt-dlp), whisper.cpp oficial para Windows (x64 ou ARM64), ambiente Python e modelo.
- Detecção de cenas não quebra mais com caminho de Windows (antes o filtro do ffmpeg falhava calado e o vídeo virava 1 cena só); agora falha com erro se o ffmpeg não gerar as notas.
- Texto sempre em UTF-8 (acentos e ⚡ no Windows); o comando `debulhar` acha o Python do ambiente no Windows.
- Cookies do Instagram no Windows pelo Firefox.
- Testes automáticos no GitHub Actions: instalação do zero + testes em Windows e Mac a cada mudança (com o modelo tiny, para ser rápido).

## v1.2 · 16/12/2026 · nota sem medidor

- A nota de cada cena começa só pela duração (`1.25s. ...`): saíram o número de movimento (⚡) e "estável/média/tremida", que não dizem quem se mexe e quase não variam entre cenas. A legenda que explicava o ⚡ saiu junto. O movimento continua medido no JSON dos planos, para uso interno.
- Mescla (barra do HTML e `debulhar mesclar`) passa a somar só a duração da nota.

## v1.3 · 16/12/2026 · mescla por caixinhas

- A barra "Mesclar cenas" troca os dois menus (cena X com cena Y) por uma caixinha "juntar" em cada cena: um clique em "Mesclar marcadas" junta todos os grupos de cenas vizinhas marcadas de uma vez; Desfazer volta o lote inteiro. As caixinhas não vão para o HTML salvo.

## v1.4 · 17/12/2026 · Mac Intel

- No Mac Intel o Homebrew está no nível 3 de suporte: sem pacotes prontos, compila tudo (no teste do GitHub, 73 min só para o ffmpeg e dependências). O instalador avisa disso e passa a conferir se o programa ficou instalado, em vez de confiar no código de saída do brew, que devolveu erro depois de instalar o ffmpeg.
- Mac Intel (macos-15-intel) entra nos testes automáticos.
- yt-dlp sai do Homebrew e do winget: vai no ambiente Python da skill (`debulhar baixar`), sem compilar nada e atualizado a cada instalação. No Intel, o brew compilava um Python inteiro só para ele e falhava.

## v1.5 · 17/12/2026 · Mac Intel sem Homebrew

- O Homebrew parou de gerar pacotes prontos para Mac Intel; no teste do GitHub ele compilou por mais de 1 h e falhou no whisper.cpp. No Intel o instalador agora não usa Homebrew: Python 3.12 pronto pelo uv, ffmpeg pelo imageio-ffmpeg e whisper.cpp pelo pywhispercpp (todos com pacote pronto para Intel), com `ffmpeg` e `whisper-cli` em `bin/` da skill. Sem ffprobe, motor e clipes leem duração e fps pelo opencv.
- Volta o `brew install` simples no Mac de chip Apple (o aviso de compilação longa da v1.4 sai).

## v1.6 · 17/12/2026 · contraste garantido

- O selo (ex.: "texto animado") saía na cor do texto da página sobre o fundo da nota: num tema claro com nota escura, ficava preto sobre preto. Agora todo texto sobre cor (selo, nota, cabeçalho, botões, tempo da cena, títulos de seção) passa por `texto_sobre`: usa a cor do tema se ela tiver contraste suficiente (4,5:1; 3:1 para texto de destaque e secundário), senão branco ou quase preto, o que contrastar mais.

## v1.7 · 17/12/2026 · atualização automática

- `debulhar atualizar`: pergunta ao GitHub qual é o último commit da main que passou nos testes (Windows, Mac Intel e Mac de chip Apple) e, se for diferente do instalado (`.versao`), baixa e reinstala sem rodar os testes de novo. Sem internet, segue com a versão que tem. O passo 0 da skill roda isso a cada `/debulhar` e manda reler o SKILL.md quando atualiza.
- Os instaladores gravam o commit em `.versao` e aceitam `DEBULHAR_VERSAO` e `DEBULHAR_SEM_TESTE=1`.

## v1.8 · 19/12/2026 · loop em todo HTML

- O catálogo acha a pasta `clipes` sozinho e para com erro se alguma cena estiver sem clipe;
  `--sem-clipes` monta a versão parada, só a pedido.
- SKILL.md: regra "Loop em todo HTML". Versão curta, de celular e artefato também levam os
  clipes mudos em loop, não só o catálogo.
- Testes: catálogo sem `--clipes`, pasta de clipes ausente e `--sem-clipes`.

## v1.9 · 19/12/2026 · biblioteca

- Todo catálogo montado entra sozinho na biblioteca (`~/.debulhar`): cópia do HTML, capa e clipe. A pasta fica fora da skill, então a atualização não encosta nela. Refazer o catálogo atualiza o item e mantém título editado, categoria, coleções, favorito e nota.
- `debulhar painel`: página local com todos os vídeos debulhados, clipe em loop, busca até no texto das cenas, categorias, coleções, favoritos, notas e seleção de vários. Tirar da biblioteca não apaga arquivo.
- `debulhar biblioteca listar | organizar | importar | registrar`. `importar` traz os catálogos feitos antes desta versão.
- `debulhar catalogo` ganha `--categoria`, `--capa` e `--fora-da-biblioteca`. Se a biblioteca falhar, o catálogo sai do mesmo jeito, com um aviso.
- O painel só atende o próprio computador (127.0.0.1, portas 4848 a 4867) e recusa pedido vindo de outro site.
- Com pouca energia ligada, o Safari (iPhone e Mac) não toca vídeo sozinho: catálogo e painel mostram "Toque para ligar os clipes", e um toque liga todos.
