---
name: debulhar
description: Use quando o usuário digitar /debulhar ou pedir para "debulhar", "destrinchar" ou "decupar cena a cena" um vídeo curto (reel ou post de Instagram, TikTok, Shorts, por URL, ou um arquivo local) e quiser o pacote completo até o catálogo visual (cenas, frames, clipe em loop por cena, trilha, descrições). Não usar para só baixar um vídeo nem para bruto longo (mais de uns 5 minutos). Também quando a pessoa pedir para abrir, procurar ou organizar a biblioteca (o painel, as coleções) de vídeos que já debulhou.
---

# Debulhar: vídeo curto → catálogo cena a cena

Baixa o vídeo, divide em cenas sem perder transição, mede movimento e estabilidade por
pixel, transcreve a trilha, descreve cada cena OLHANDO os frames e entrega um catálogo
HTML autocontido: um clipe mudo em loop por cena, com o frame escolhido de capa. O arquivo
abre em qualquer navegador (iPhone inclusive), sem internet, e cabe no WhatsApp.
Nada é apagado: o que sobra vai para `descartados/`.

As etapas determinísticas passam todas pelo comando `~/.claude/skills/debulhar/debulhar`.
O Bash não guarda variável entre chamadas: escreva o caminho inteiro em cada comando.
No Windows o Claude Code usa o Git Bash: os mesmos comandos valem, com `~` apontando para
a pasta do usuário.

## 0. Atualizar e conferir a instalação

```bash
~/.claude/skills/debulhar/debulhar atualizar
~/.claude/skills/debulhar/debulhar checar
```
`atualizar` instala sozinho a última versão que passou nos testes do GitHub (leva menos de
1 s quando já está em dia). Se ele disser "atualizado", **leia este SKILL.md de novo**
antes de seguir: as instruções podem ter mudado.
Se o `checar` mostrar algo como FALTA, peça ao usuário para rodar o instalador do repositório.

## Passos

1. **Download** (pule se o vídeo já é local). Crie a pasta de destino que o usuário
   indicou (não pergunte se ele já disse; sem indicação, uma pasta com o id do post dentro
   da pasta atual).
   ```bash
   ~/.claude/skills/debulhar/debulhar baixar --cookies-from-browser chrome \
     -o "DESTINO/%(title).80s [%(id)s].%(ext)s" URL
   ```
   Instagram exige estar logado: os cookies vêm do navegador. Se der erro de login, troque
   `chrome` por `safari`, `firefox` ou `brave` (o navegador em que o usuário está logado);
   se nenhum funcionar, peça para ele baixar o vídeo e passar o arquivo. **No Windows,
   comece pelo `firefox`**: o Chrome e o Edge de lá travam a leitura dos cookies. Carrossel com
   fotos dá erro "No video formats" nos itens que são foto: use só o item de vídeo.

2. **Cenas + frames** (rode o comando, não reimplemente a detecção):
   ```bash
   ~/.claude/skills/debulhar/debulhar cenas --video "CAMINHO.mp4"
   ```
   Sai um JSON com os planos (in, out, movimento de 0 a 100, estabilidade) e até
   3 frames por cena em `_DECUPA/frames/` (início, meio e fim do plano).

3. **Clipes** (1 MP4 mudo por cena, baixa qualidade de propósito: é prévia; 360 px,
   15 quadros/s, uns 15 KB por cena; cena maior que 4 s fica com o trecho do meio):
   ```bash
   ~/.claude/skills/debulhar/debulhar clipes --cenas "_DECUPA/cenas/<slug>.json" \
     --folha "<pasta temporária>/pontas.jpg"
   ```
   `--folha` grava `pontas_01.jpg` (uma folha a cada 30 cenas) com o primeiro e o último
   quadro de cada clipe. **Leia a folha junto com os frames no passo 5**, antes de
   descrever: o frame parado engana. Já aconteceu de uma "vinheta" ser uma grade passando
   na frente da lente, de um "preto final" ser fade-out e de o fim de uma cena ter uma
   cortina em primeiro plano. Se a ponta mostrar outra coisa, olhe a cena quadro a quadro:
   `ffmpeg -v error -ss IN -i V -t DUR -vf "scale=240:-2,tile=6x3" -frames:v 1 x.jpg`.

4. **Trilha**:
   ```bash
   ~/.claude/skills/debulhar/debulhar trilha "CAMINHO.mp4"
   ```
   Salve em `_DECUPA/trilha.txt` a saída crua + 1 linha sua de leitura.
   - Só `[Music]`, `*music*` ou `♪`: registre "música sem fala detectada" e pare. Não
     invente letra nem gênero.
   - Linhas repetidas em loop, ou "Thank you." e "We'll see you next time" soltos sobre
     música: alucinação do whisper. Rode de novo com `-mc 0` no fim do comando; se
     continuar, registre como música sem fala.
   - Fala real: a transcrição entra no panorama e na descrição das cenas em que ocorre.

5. **Ler e descrever.** Leia com Read os frames de cada cena e a folha de pontas. Depois
   escreva em `_DECUPA/`:
   - `descricoes.json`: **1 entrada por cena**, `{n, t, img, desc}`. `n` = número da CENA
     (1..N, não o NNNN do arquivo); `img` = arquivo do frame escolhido (o do meio, a não
     ser que um evento visual, como cartela, logo ou gesto, só apareça em outro);
     `t` = timestamp desse frame; `desc` condensa a cena inteira (o que muda do início ao
     fim). Peça finalizada (reel de marca, publicidade) leva descrição com o contexto da
     campanha; material bruto leva descrição neutra.
   - `secoes.json`: 1 seção por cena, `{eyebrow, nome, de, ate, nota}`, com
     `de` = `ate` = n. `nome` no formato fixo `CENA N · in–out s · título`
     (ex.: `CENA 3 · 4.50–5.96s · Falando para a câmera`) e `nota` começando com
     `<dur>s.` (ex.: `1.25s. Close frontal, fundo de madeira.`), seguida de enquadramento e
     cor. A mescla do catálogo lê esses dois formatos: não mude. Não ponha o número de
     movimento nem "estável/média/tremida" na nota: o número não diz quem se mexe e quase
     não varia entre cenas; ele fica no JSON dos planos para uso interno (achar emenda
     suspeita, por exemplo). `eyebrow` agrupa cenas (look, lugar, bloco).
   - `selos.json`: só elementos GRÁFICOS sobre a imagem (cartela, logo animado, legenda),
     ex.: `{"7": ["cartela · logo"]}`. Letreiro filmado na cena não é selo (vai na
     descrição). Não ponha selo "vertical": o montador detecta retrato sozinho.
   - `tema.json`: cores da marca; sem guia, deduza dos próprios frames (fachada,
     embalagem, paleta dominante). Chaves: `bg fg mut ac card borda hbg hfg notabg notafg`
     (cores) e `serif sans` (fontes). **Sempre** defina `notabg` e `notafg` legíveis entre
     si.
   - `panorama.txt`: 1 parágrafo sobre o filme (estrutura, blocos de cenas, trilha). Total
     escrito como "N cenas" ou "N planos"; nada derivado da contagem (média de duração por
     plano fica errada depois de uma mescla).

6. **Curadoria** (1 frame por cena fica no acervo; os outros vão para `descartados/`).
   `--manter` = os NNNN dos arquivos usados em `img`, EXATAMENTE esses (senão o catálogo
   aponta para um frame que foi para `descartados/` e o take sai sem imagem):
   ```bash
   ~/.claude/skills/debulhar/debulhar curar --sidecar "_DECUPA/frames/<slug>.json" --manter 2,5,8
   ```

7. **Catálogo**:
   ```bash
   ~/.claude/skills/debulhar/debulhar catalogo \
     --descricoes _DECUPA/descricoes.json --frames _DECUPA/frames \
     --secoes _DECUPA/secoes.json --selos _DECUPA/selos.json --tema _DECUPA/tema.json \
     --clipes _DECUPA/clipes --mesclar --thumb-px 320 \
     --titulo "Título · autor" --eyebrow "Decupagem cena a cena" \
     --meta "Fonte: URL sem https · 34,4 s · 25 fps · 1440×1080 · N cenas · clipe em loop por cena" \
     --panorama "$(cat _DECUPA/panorama.txt)" --categoria "CATEGORIA" --saida "DESTINO/<NOME>_catalogo.html"
   ```
   `--categoria`: ver "Biblioteca" abaixo.
   Confira que a linha `OK ...` diz N takes e N clipes, com N = número de cenas.
   O catálogo traz:
   - a barra "Mesclar cenas": ligada, cada cena ganha uma caixinha "juntar", e um clique em
     "Mesclar marcadas" junta todos os grupos de cenas vizinhas marcadas, no próprio HTML como se a decupagem sempre
     tivesse sido assim: renumera títulos, `#N`, menções "cena N" e totais, recalcula a
     nota e não deixa nenhum registro da mescla. Desfazer volta, o navegador guarda, e
     "Salvar HTML" baixa a página limpa com o mesmo nome. O clipe é o da cena de menor
     número.

8. **Entrega**: escreva `HISTORICO_<NOME>.md` ao lado do HTML (versão, data, parâmetros
   técnicos, o que mudou em cada versão), cite os caminhos absolutos dos arquivos e abra o
   catálogo (`open` no Mac, `start ""` no Windows). Diga também que ele já está na
   biblioteca, em qual categoria, e que é só pedir "abre minha biblioteca".

## Biblioteca

Todo catálogo montado entra sozinho na biblioteca da pessoa (`~/.debulhar`, só neste
computador): um painel com tudo que ela já debulhou, com busca (inclusive no texto das cenas),
categoria, coleções, favoritos e notas.

```bash
~/.claude/skills/debulhar/debulhar painel                     # abre no navegador
~/.claude/skills/debulhar/debulhar painel --parar
~/.claude/skills/debulhar/debulhar biblioteca listar          # itens, categorias e coleções
~/.claude/skills/debulhar/debulhar biblioteca organizar --id ID --categoria "Hotel" --colecao "Luz"
~/.claude/skills/debulhar/debulhar biblioteca importar "PASTA"  # catálogos feitos antes da biblioteca
```
- **Categoria:** 1 por item, curta, o assunto do vídeo (Hotel, Moda, Comida). Antes do
  passo 7, veja as que já existem com `biblioteca listar` e reaproveite; crie outra só se
  nenhuma servir. Refazer o catálogo não troca a categoria que a pessoa escolheu.
- **Coleções:** são da pessoa. Só mexa quando ela pedir ("põe na coleção X").
- Se a linha `na biblioteca: ...` não sair depois do `OK`, o catálogo está pronto, mas não foi
  guardado: leia o AVISO e resolva.
- Se a biblioteca estiver vazia e a pessoa já tiver debulhado antes, ofereça `importar` e
  pergunte em que pasta estão.
- No painel, a mescla feita na barra não fica guardada ao fechar a página: "Salvar HTML"
  baixa a versão mesclada; para valer na biblioteca, faça a mescla nos dados.
- O painel abre só neste computador. No celular, mande o HTML do catálogo.
- Não edite `~/.debulhar/biblioteca.json` à mão. A versão anterior fica em
  `biblioteca.json.anterior`.

## Loop em todo HTML

**Todo HTML que sair daqui mostra as cenas em loop, como GIF**: o catálogo, uma versão curta
ou de celular e qualquer página criada como artefato. Foto parada no lugar da cena só se a
pessoa pedir.

- **Catálogo:** o montador acha a pasta `clipes` sozinho e para com erro se faltar clipe de
  alguma cena. `--sem-clipes` só a pedido.
- **Artefato:** use o próprio catálogo, montado sem `--mesclar`, com outro nome em `--saida` e
  com `--fora-da-biblioteca` (já está lá) (a página do artefato não
  deixa baixar arquivo, então "Salvar HTML" não funcionaria lá).
- **Página escrita à parte (resumo curto, celular):** copie do catálogo os
  `<video class="clip" poster=... data-mp4=... muted loop playsinline>` e o script
  `JS_CLIPES` do `montar_catalogo.py`. Não use `data:` direto no `src` (falha no Safari) nem GIF
  de verdade (passa de 20 MB). Clipe dentro de bloco fechado começa quando o bloco abre.
- **Confira antes de entregar:** o número de `<video` com `data-mp4` é igual ao de cenas
  mostradas, e os clipes tocam no navegador.
- Com pouca energia ligada (iPhone ou Mac), o Safari não toca vídeo sozinho: a página mostra
  "Toque para ligar os clipes" e um toque liga todos.
- Prévia de arquivo que não roda script (a do WhatsApp, por exemplo) mostra só a capa: avise
  para abrir no Safari ou no Chrome.

## Mescla pedida no chat

Quando o usuário disser que duas ou mais cenas são uma só (o detector partiu um plano
contínuo), o erro é da decupagem: corrija nos DADOS, não na barra do HTML.
```bash
~/.claude/skills/debulhar/debulhar mesclar --decupa "DESTINO/_DECUPA" --mesclas "12-13,24-25"
```
Números na numeração atual. O comando junta os planos (duração soma, movimento em média ponderada,
estabilidade a pior), renumera descrições, seções, menções "cena N" e o panorama, manda
frames e clipes velhos para `descartados/` e refaz os clipes. Depois:
1. reescreva `desc` e o texto da `nota` das cenas em `reescrever` como um texto só;
2. resolva os `avisos` (ex.: "cenas 12 e 12");
3. atualize o total em `--meta` e refaça o catálogo;
4. registre a mescla no HISTORICO e em nenhum outro lugar.

## Escrita

- Português claro, sem travessão (—): use vírgula, dois-pontos ou ponto.
- **Transição só quando conferida quadro a quadro** (chicote, borrão de movimento,
  cortina, fade, corte casado, pulo de enquadramento). O detector só sabe que a imagem
  mudou entre dois quadros; um borrão que termina em corte também parece corte seco.
  Sem conferência, não fale da transição. Técnica que não dá para cravar (obturador
  lento ou efeito de edição) também não se afirma.
- Menção a outra cena sempre como "cena N" ou "cenas N a M" (nunca "a da 19"): é o que
  a mescla consegue renumerar.
- Correção sai como se sempre tivesse sido assim: nada de "corrigido", "mesclada" ou
  "+ #13" no catálogo. O que mudou vai no HISTORICO.

## Armadilhas

| Sintoma | Correção |
|---|---|
| Catálogo com 3 frames quase iguais por cena | Os 3 frames são para VOCÊ ler; o catálogo leva 1 por cena (passo 6) |
| Take sem imagem no catálogo | `--manter` não bateu com os `img` do descricoes.json |
| Nota ilegível (caixa escura, texto escuro) | Tema sempre com `notabg` e `notafg` |
| Miniatura 9:16 esmagada | Já é detectado; não force selo "vertical" |
| Whisper "transcreve" letra de música | Música sem fala, ponto final; loop de linhas = `-mc 0` |
| yt-dlp pede login | `--cookies-from-browser` com o navegador logado |
| Vontade de apagar frames ou clipes | Nunca: `descartados/` |
| Nota diz "corte duro" em toda cena | Não é leitura de edição: fora da nota (ver Escrita) |
| GIF de verdade por cena | Não: 30 GIFs passam de 20 MB; o MP4 mudo faz o mesmo com uns 500 KB |
| Versão de celular ou artefato saiu com foto parada | Ver "Loop em todo HTML": os clipes vão em toda página |
| Clipe não toca no iPhone | O montador já resolve (MP4 vira Blob por JS; `data:` direto em `<video>` falha no Safari) |

## Saída

```
DESTINO/
  <video>.mp4
  <NOME>_catalogo.html        autocontido
  HISTORICO_<NOME>.md
  _DECUPA/
    frames/  <slug>_NNNN_<t>s.jpg (1 por cena) + <slug>.json + descartados/
    clipes/  <slug>_cena_NNN.mp4 (1 por cena) + clipes.json
    cenas/   <slug>.json (planos com movimento e estabilidade)
    trilha.txt  descricoes.json  secoes.json  selos.json  tema.json  panorama.txt
```
