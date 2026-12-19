# debulhar

Skill para o [Claude Code](https://claude.com/claude-code) que transforma um vídeo curto
(reel do Instagram, TikTok, Shorts ou arquivo local) num **catálogo cena a cena**: um
arquivo HTML único com um clipe mudo em loop por cena, descrição de cada uma, trilha transcrita e um panorama do filme.

O catálogo abre em qualquer navegador (iPhone inclusive), funciona sem internet e é leve
o bastante para mandar por WhatsApp.

## O que precisa

- Mac (Apple Silicon ou Intel) ou Windows 10/11. **Em Mac Intel** não precisa de Homebrew
  (ele parou de ter pacotes prontos para Intel): o instalador traz Python, ffmpeg e whisper
  prontos por conta própria. A transcrição de cada vídeo é mais lenta que num Mac novo
- [Claude Code](https://claude.com/claude-code) com uma conta Claude: é o modelo que olha
  os frames e escreve as descrições
- No Mac, [Homebrew](https://brew.sh). No Windows, o winget (já vem no Windows 11; no 10,
  é o "Instalador de Aplicativo" da Microsoft Store)
- Uns 3 GB livres (2 GB são do modelo de transcrição)
- Para Instagram: estar logado no Instagram em algum navegador (Chrome, Safari, Firefox
  ou Brave). O download usa os cookies desse navegador; na primeira vez o macOS pede
  permissão. **No Windows, use o Firefox**: o Chrome e o Edge de lá não deixam ler os
  cookies.

## Instalar

### Mac

```bash
git clone https://github.com/leosgf-cyber/debulhar.git
cd debulhar
./instalar.sh
```

### Windows

No PowerShell (se não tiver Git, baixe o zip pelo botão "Code" do GitHub e descompacte):

```powershell
git clone https://github.com/leosgf-cyber/debulhar.git
cd debulhar
powershell -ExecutionPolicy Bypass -File .\instalar.ps1
```

Se o script disser que instalou algo mas não acha o comando, feche e abra o PowerShell
e rode de novo.

### O que o instalador faz

1. instala `ffmpeg` e o whisper.cpp (Homebrew no Mac; winget e o binário oficial do
   whisper.cpp no Windows, junto com Git e Python se faltarem);
2. copia a skill para `~/.claude/skills/debulhar`;
3. cria um ambiente Python próprio com opencv, numpy, pillow e yt-dlp (atualizado a cada
   instalação, porque o Instagram muda com frequência);
4. baixa o modelo de transcrição `ggml-large-v3-turbo` (1,6 GB, só na primeira vez);
5. roda os testes, incluindo um de ponta a ponta com um vídeo sintético.

**Atualização automática:** a cada `/debulhar`, a skill confere no GitHub se há versão nova
e se atualiza sozinha (uns 30 s; programas e modelo já instalados são pulados). Só entra
versão que passou nos testes: a cada mudança, o GitHub instala e testa do zero num Windows,
num Mac Intel e num Mac de chip Apple (aba Actions). Sem internet, segue com a versão que
tem. Para forçar: `~/.claude/skills/debulhar/debulhar atualizar`.

## Usar

No Claude Code, em qualquer pasta:

```
/debulhar https://www.instagram.com/p/XXXXXXXXXXX/
```

ou "debulha esse vídeo: /caminho/do/video.mp4". Para escolher onde salvar, diga a pasta
no mesmo pedido.

Sai uma pasta com:

```
<video>.mp4
<NOME>_catalogo.html     o catálogo
HISTORICO_<NOME>.md      versões e parâmetros
_DECUPA/                 frames, clipes, planos, trilha e os textos do catálogo
```

## Biblioteca

Cada vídeo debulhado entra sozinho na sua biblioteca. Para voltar neles, peça ao Claude
"abre minha biblioteca" ou rode:

```bash
~/.claude/skills/debulhar/debulhar painel
```

Abre no navegador uma página com todos os catálogos, o clipe de capa em loop, e nela você:

- busca por título, autor ou pelo que acontece numa cena ("bolinho", "reflexo na janela");
- põe uma **categoria** em cada vídeo e monta **coleções** (um vídeo pode estar em várias),
  um por um ou marcando vários de uma vez;
- marca favoritos, escreve notas e muda o título.

Tirar um vídeo da biblioteca não apaga nenhum arquivo. Para trazer o que você debulhou antes
desta versão, peça "importa meus catálogos da pasta X".

## Como ler o catálogo

- Cada cena tem um título `CENA N · início–fim s · título` e uma nota com a duração,
  o enquadramento e a cor, como `1.25s. Close frontal, fundo de madeira.`
- A barra **Mesclar cenas** junta cenas que o detector separou à toa: marque a caixinha
  "juntar" das cenas e clique em **Mesclar marcadas** (junta vários grupos de uma vez). A numeração e os
  totais se refazem como se tivesse sido sempre assim; **Desfazer** volta e
  **Salvar HTML** baixa a versão limpa. Se pedir a mescla no chat, o Claude corrige direto
  nos dados e refaz o catálogo.

## Como funciona

| Etapa | O que faz | Quem faz |
|---|---|---|
| Download | baixa o vídeo | `debulhar baixar` (yt-dlp) |
| Cenas | acha os cortes com duas réguas (corte seco e dissolve), mede movimento e estabilidade por pixel, tira 3 frames por cena | `debulhar cenas` |
| Clipes | 1 MP4 mudo de baixa qualidade por cena, mais uma folha com o 1º e o último quadro de cada uma | `debulhar clipes` |
| Trilha | transcrição local | `debulhar trilha` (whisper.cpp) |
| Descrição | olha os frames e as pontas e escreve cena a cena | Claude |
| Catálogo | monta o HTML autocontido | `debulhar catalogo` |

O comando `~/.claude/skills/debulhar/debulhar checar` mostra o que está instalado.

## Privacidade e direitos

- Download, corte, clipes e transcrição rodam no seu Mac.
- Os frames, as folhas de pontas e a transcrição são lidos pelo Claude na conversa, como
  qualquer arquivo que você mostra ao Claude Code.
- A biblioteca fica em `~/.debulhar`, no seu computador, e o painel só abre nele: nada vai
  para a internet.
- O catálogo contém frames e trechos do vídeo: use com vídeos que você tem direito de
  analisar e tome cuidado ao compartilhar material de terceiros.

## Desinstalar

```bash
~/.claude/skills/debulhar/debulhar painel --parar
rm -rf ~/.claude/skills/debulhar
```
No Windows: rode o primeiro comando no Git Bash e apague a pasta `.claude\skills\debulhar` dentro da sua pasta de usuário.

A biblioteca continua em `~/.debulhar`. Apague essa pasta também só se não quiser mais os
catálogos guardados nela.

## Licença

MIT. Veja [LICENSE](LICENSE).
