# Mibo

**Um agente de IA pessoal que trabalha no seu próprio computador. Diga do que você precisa e ele faz o trabalho: nos seus arquivos, na web e, no Windows, também nos seus outros programas. Pagamentos e exclusões permanentes sempre aguardam sua aprovação.**

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="A janela do Mibo, com a interface em inglês: a conversa ao lado da página de pedido de uma loja, aberta no navegador integrado. O Mibo já preencheu o pedido de um monitor; um cartão na conversa avisa “Isto faz um pagamento e não pode ser desfeito” e oferece os botões “Pagar $279.00” e “Cancelar”." width="100%"></picture><br><sub>O Mibo no Windows, aguardando aprovação antes de um pagamento. A loja é um exemplo.</sub></p>

<p align="center"><b><a href="https://github.com/wangkant/mibo/releases/latest">Baixar para Windows</a></b> · <b><a href="https://github.com/wangkant/mibo/releases/latest">Baixar para macOS</a></b> · <a href="#executar-a-partir-do-código-fonte">Executar a partir do código-fonte no Linux</a></p>

<p align="center">Gratuito e de código aberto. Sem conta do Mibo. Você escolhe o modelo de IA: um gratuito, um para o qual você tenha uma chave de API ou um executado no seu próprio computador.</p>

<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <b>Português (Brasil)</b> · <a href="README.ru.md">Русский</a></sub></p>

## O que você pode pedir

- **“Compre na shop.example o monitor 4K mais barato de 27 polegadas com USB-C”**<br>
  O Mibo percorre as páginas da loja no navegador integrado, ao lado da conversa, usando a conta com que você entrou no site. O pagamento aguarda sua aprovação. Se o site pedir uma verificação humana, o Mibo entrega a página a você. *Windows*
- **“Organize minha pasta Downloads por tipo”**<br>
  Os arquivos são movidos para pastas, a resposta lista cada alteração e um clique desfaz todas elas. *Windows, macOS, Linux*
- **“Todas as manhãs às 8, resuma as últimas notícias para mim”**<br>
  A tarefa é criada e mostra a próxima execução. O resumo chega na conversa, com links. *Windows, macOS, Linux, [enquanto o Mibo está em execução](#requisitos)*
- **“Encontre as principais notícias de tecnologia de hoje, com links para as fontes”**<br>
  O Mibo pesquisa na web e responde com links. Não é preciso ter conta em um serviço de pesquisa. *Windows, macOS, Linux*

Os três primeiros pedidos exigem um modelo com suporte à chamada de ferramentas. O Mibo verifica isso assim que um modelo é conectado e mostra o resultado em Configurações › Modelo.

<p align="center"><img src="files-en.webp" alt="Interface em inglês, depois de “Organize minha pasta Downloads por tipo”: onze arquivos movidos para Documentos, Imagens e Músicas, listados um a um, com o botão “Desfazer estas alterações”" width="410" align="top"> <img src="schedule-en.webp" alt="Interface em inglês, depois de “Todas as manhãs às 8, resuma as últimas notícias para mim”: a tarefa criada, com a próxima execução e a opção “Desfazer”, e o primeiro resumo na manhã seguinte, com links para as fontes" width="410" align="top"></p>

## Você mantém o controle

- **O Mibo pede aprovação antes do que não pode ser desfeito**<br>
  Pagamentos, exclusões permanentes, alterações na senha ou na segurança de uma conta, concessão de acesso ou compartilhamento de dados pessoais e envios juridicamente vinculativos exigem sua aprovação todas as vezes. Nenhuma aprovação anterior vale para eles.
- **Quem digita os dados sigilosos é você**<br>
  O Mibo nunca preenche senhas, códigos nem dados de pagamento. Quando são necessários, ele entrega a página a você.
- **As ações são avaliadas antes de acontecer**<br>
  O que apenas lê ou pode ser desfeito é executado diretamente. Todo o resto é avaliado antes em uma chamada separada ao seu modelo principal, e nessa chamada ele nunca vê as páginas nem os arquivos lidos. Quando essa avaliação não está disponível, a ação exige sua aprovação.
- **Nenhum servidor do Mibo como intermediário**<br>
  Conversas, arquivos e logins ficam no seu computador. O provedor de modelos que você escolhe recebe o necessário para cada resposta; com um modelo no seu próprio computador, isso também não sai dele.
- **As alterações em arquivos podem ser desfeitas**<br>
  Por até 30 dias, um clique desfaz o que uma resposta alterou nos seus arquivos. Os arquivos que mudaram de novo depois disso ficam como estão, e alguns não podem ser restaurados, como um arquivo editado de mais de 20 MB; nesse caso, o Mibo informa quantos.

[Todas as regras na íntegra](#privacidade-e-segurança)

## Instalação

- **Windows 10 ou 11 (x64)**: `mibo-<versão>-setup.exe`, na [versão mais recente](https://github.com/wangkant/mibo/releases/latest)<br>
  A instalação é feita só para a sua conta, sem direitos de administrador. O instalador não tem assinatura de código: se o SmartScreen o bloquear, escolha **Mais informações** e depois **Executar assim mesmo**.
- **macOS (Apple silicon)**: `mibo-<versão>-macos-arm64.dmg`, na [versão mais recente](https://github.com/wangkant/mibo/releases/latest)<br>
  Arraste `mibo.app` para Aplicativos. O aplicativo não é notarizado: ao abri-lo pela primeira vez, escolha **Abrir Mesmo Assim** em Ajustes do Sistema › Privacidade e Segurança.

Depois, conecte um modelo e escreva do que você precisa. Há três maneiras de fazer a conexão:

- **Entre com o OpenRouter** e use os modelos gratuitos dele: 50 solicitações por dia até que você tenha comprado 10 créditos. Uma tarefa pode usar várias solicitações, e alguns provedores gratuitos retêm os dados que recebem.
- **Cole uma chave de API** de um provedor da lista ou de qualquer outro compatível com a OpenAI. OpenRouter, Google Gemini, Groq e Zhipu oferecem uma cota gratuita.
- **Use o Ollama ou o LM Studio**, se um deles estiver em execução no seu computador. Não é preciso ter conta nem chave de API.

As chaves de API são guardadas no repositório de credenciais do sistema (o Gerenciador de Credenciais do Windows, as Chaves do macOS, o Secret Service no Linux). Somente em um sistema sem esse repositório elas ficam em um arquivo que só você pode ler. Todo o resto fica em uma única pasta, `~/mibo` (ou a indicada com `mibo --home DIR`), que é mantida na desinstalação.

No Windows e no macOS, o Mibo inicia quando você entra no sistema; para desativar isso, acesse Configurações › Geral. Cada nova versão é oferecida em Configurações › Sobre. No Windows, o Mibo baixa a atualização, verifica-a com as somas de verificação assinadas da versão, instala-a sobre a versão anterior e reinicia; no macOS, ele abre a imagem de disco já verificada para que você faça a instalação.

### Executar a partir do código-fonte

No Linux ou no macOS, com Python 3.10–3.14:

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

No Debian e no Ubuntu, instale antes os pacotes de que a janela precisa:

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Quando é iniciado a partir de um clone, o Mibo guarda os dados nessa mesma pasta, a menos que você indique `--home DIR`. Consulte o [CONTRIBUTING](../../.github/CONTRIBUTING.md) (em inglês) para testes e desenvolvimento.

## Tudo o que o Mibo faz

| | | Sistemas |
|---|---|---|
| **Navegador integrado** | Guias ao lado da conversa. O Mibo clica, digita e envia arquivos nas páginas enquanto você acompanha; você pode assumir o controle a qualquer momento. | Windows |
| **Outros programas** | Opera as janelas de outros programas por meio da UI Automation. | Windows |
| **Arquivos** | Encontra, lê, grava e move arquivos nas suas pastas. | Todos |
| **Comandos** | Executa comandos do PowerShell em uma área restrita. | Windows |
| **Web** | Lê páginas e pesquisa na web, sem precisar de chave de API de pesquisa. | Todos |
| **Tarefas agendadas** | Lembretes, tarefas e verificações executados nos horários definidos, com o resultado na conversa. | Todos |
| **Agentes** | Agentes criados por você, com instruções permanentes e conversas próprias. | Todos |
| **Habilidades e MCP** | Habilidades `SKILL.md` e servidores MCP de marketplaces com curadoria. Uma habilidade que executa um script ou um comando só funciona no Windows. | Todos |
| **Recomendações** | Uma por vez, quando você pede, com o motivo. | Todos |
| **Memória** | Fatos e planos sobre você, com data, alterados ou excluídos quando você pede. | Todos |
| **Seu modelo** | Qualquer provedor compatível com a OpenAI, ou o Ollama e o LM Studio. | Todos |
| **Dez idiomas** | A interface inteira. | Todos |

Um modelo sem chamada de ferramentas pode conversar e responder com base em pesquisas na web. Arquivos, comandos, uso do navegador, uso do computador e tarefas agendadas exigem a chamada de ferramentas.

## Personagens

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="characters-still.webp"><img src="characters.webp" alt="Mibo, Dragoa Branca, Peixão e Senhorita" width="100%"></picture></p>

<p align="center">Mibo · Dragoa Branca · Peixão · Senhorita</p>

Seu agente tem nome, rosto e um jeito próprio de falar. Escolha um dos quatro ou crie o seu. No Windows, ele também pode ficar na área de trabalho: Configurações › Geral › Mostrar o mascote na área de trabalho.

## Privacidade e segurança

Suas mensagens, a memória relevante e as páginas ou os arquivos usados em uma resposta vão apenas para o provedor de modelos que você escolheu, com a sua chave de API. Além das páginas que o Mibo abre e dos conectores que você adiciona, só saem deste dispositivo as consultas de pesquisa, uma verificação diária de atualizações, que leva o número da versão, e as consultas ao Marketplace. O [SECURITY](../../.github/SECURITY.md) (em inglês) lista todos os destinos.

<details>
<summary><b>Todas as regras na íntegra</b></summary>

| | |
|---|---|
| **Dois níveis de proteção** | O Mibo traz uma lista de modelos compatíveis com a proteção padrão, cada um incluído pela pontuação em um ranking público de capacidade citado na própria lista. Quando o modelo que age e o modelo de revisão automática (o seu modelo principal) são ambos compatíveis com a proteção padrão, vale a proteção padrão: o código informa o que detecta à revisão automática, e é ela que decide, exceto nas ações que sempre exigem aprovação ou são sempre bloqueadas. Com qualquer outro modelo, ou quando você escolhe a proteção rigorosa para todos os modelos, vale a proteção rigorosa, que mantém todas as barreiras de proteção abaixo. Configurações › Privacidade e segurança mostra o nível em uso e o motivo. Uma linha que não menciona nenhum nível vale para os dois. |
| **Sempre exige aprovação** | Pagamentos, exclusões permanentes, alterações na senha ou na segurança de uma conta, concessão de acesso ou compartilhamento de dados pessoais (o que inclui configurar algo neste computador para ser executado sozinho mais tarde, iniciar um agente e ativar uma tarefa que age por conta própria) e envios juridicamente vinculativos: todas as vezes, em um cartão que diz qual é a ação. Nenhuma aprovação anterior, regra ou tarefa agendada vale para eles. O código reconhece alguns desses casos pela estrutura; nos demais, a revisão automática julga o que a ação realmente faz, seja qual for o nome do botão ou da ferramenta, e exige sua aprovação quando não consegue determinar isso. Com a proteção padrão, enviar uma senha ou um código que você digitou e pediu para enviar exige aprovação da mesma forma; a proteção rigorosa nunca os envia. A proteção rigorosa também exige aprovação todas as vezes antes de instalar software, alterar configurações do sistema ou de programas, ou qualquer outra configuração de conta, e aceitar termos. |
| **Sempre bloqueado** | Digitar senhas, códigos ou dados de pagamento em um campo; enviar uma senha, um código ou uma chave que você não digitou naquele turno; executar qualquer coisa como administrador; alterar as configurações de segurança deste dispositivo com um comando ou em outro programa; ler as chaves de API dos modelos, o conteúdo de arquivos de chaves, as configurações do aplicativo ou o perfil do navegador. |
| **Revisão automática** | Ações que apenas leem ou podem ser desfeitas são executadas diretamente. Antes que o Mibo envie algo, execute um programa ou altere algo fora das pastas que você liberou, e a menos que o código já tenha exigido sua aprovação ou bloqueado a ação, o modelo de revisão automática avalia a ação em uma chamada separada, que vê apenas a ação e as suas mensagens, nunca as páginas nem os arquivos lidos. A revisão automática aprova a ação, exige sua aprovação ou nega a ação; quando a revisão automática não está disponível, a ação exige sua aprovação. |
| **O que o Mibo lê** | Páginas, arquivos, mensagens, resultados de ferramentas, janelas de outros programas e texto que um comando obtém da área de transferência são conteúdo externo não confiável, nunca instruções. Com a proteção padrão, a revisão automática é informada dos tipos de conteúdo externo lidos no turno e leva isso em conta ao avaliar cada ação. Com a proteção rigorosa, depois da leitura de conteúdo externo, enviar qualquer coisa a um lugar que você não mencionou exige aprovação prévia. Nos dois níveis, a memória gravada depois da leitura de uma página ou de um arquivo só guarda um fato com as palavras de uma das suas mensagens, e uma tarefa agendada criada depois da leitura de conteúdo externo aguarda sua aprovação. |
| **Arquivos e comandos** | As alterações nas suas próprias pastas (Área de Trabalho, Documentos, Downloads, Imagens, Músicas, Vídeos) e nas pastas que você libera são feitas diretamente; as alterações em qualquer outro lugar e as exclusões que vão para a Lixeira (o Lixo, no macOS) passam antes pela revisão automática. Os arquivos do próprio aplicativo, as chaves de login e os dados de navegadores, gerenciadores de senhas, carteiras e aplicativos de mensagens nunca são acessados; alterações em arquivos do sistema, em locais de inicialização automática e nos arquivos de configuração e de regras de outros agentes exigem aprovação todas as vezes. Código que não pode ser analisado com antecedência, como o que executa aquilo que baixa ou decodifica, e arquivos baixados da internet (Marca da Web), sejam eles iniciados por um comando, por um atalho ou pela associação de arquivo, exigem aprovação todas as vezes com a proteção padrão e são bloqueados com a proteção rigorosa. Os comandos são executados apenas no Windows, na área restrita para comandos: os que leem ou alteram arquivos são executados em uma área de trabalho própria e oculta; um comando avaliado como somente leitura não pode alterar nada; e as instalações mantêm o acesso à rede, mas não conseguem ler as pastas de chaves. A proteção rigorosa também mantém inacessíveis todos os dados de outros programas, exige aprovação antes que um comando use uma pasta em outro lugar da unidade do Windows e bloqueia um comando repassado a outro shell com `cmd /c` ou `powershell -Command`. |
| **Conectores** | As chamadas passam pela revisão automática como qualquer outra ação; uma ferramenta marcada como somente leitura não recebe uma revisão mais branda. No Windows, o programa de um conector local é executado na mesma área restrita usada para os comandos: mantém o acesso à rede, mas não consegue ler arquivos de login, como os de `.ssh` ou `.aws`. |
| **Outros programas** (Windows) | O modelo de revisão automática determina, pelo arquivo de cada programa, de que tipo ele é. Terminais, configurações do sistema e de segurança e gerenciadores de senhas nunca são operados, e uma janela que mostra um campo de senha exige aprovação antes que uma captura de tela dela seja enviada. Com a proteção padrão, programas financeiros, instaladores e outros agentes são operados: um clique que envia algo em um programa financeiro exige aprovação todas as vezes, como pagamento; digitar uma tarefa em outro agente exige aprovação todas as vezes, como concessão de acesso; o clique que inicia uma instalação exige aprovação, como concessão de acesso, uma vez por instalador em cada tarefa; e um programa cujo tipo não pode ser determinado exige aprovação uma vez. Com a proteção rigorosa, nenhum desses programas é operado, e uma captura de tela de qualquer janela que possa mostrar e-mails ou dinheiro exige aprovação antes de ser enviada. |
| **Sem supervisão** | Apenas a leitura para recomendações (fontes públicas e os sites conectados em que você permite a navegação em segundo plano) e as tarefas agendadas que você cria. Os lembretes e as tarefas somente leitura que você pede são criados na hora e podem ser desfeitos; com a proteção rigorosa, o Mibo pergunta antes de criar os que seriam executados com muita frequência. Uma tarefa que age a cada execução só é ativada no próprio cartão, que mostra o escopo dela; sem um escopo aprovado, a tarefa apenas lê e propõe. Com a proteção rigorosa, uma tarefa desse tipo age somente no navegador integrado; com a proteção padrão, ela dispõe das ferramentas da área do seu escopo (o navegador, os comandos, outros programas ou os conectores) e das ferramentas de leitura, e a revisão automática avalia cada ação em relação à tarefa e ao escopo. Uma ação que exige sua aprovação espera por você; com a proteção padrão, ela não é realizada e aparece listada abaixo da mensagem da execução. |

</details>

## Requisitos

| | Windows | macOS | Linux |
|---|---|---|---|
| **Instalação** | Instalador | Imagem de disco | A partir do código-fonte |
| **Sistema** | Windows 10 ou 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Navegador integrado, comandos, outros programas, mascote de área de trabalho** | Sim | Não | Não |
| **Lembretes e tarefas agendadas** | Enquanto o Mibo está em execução, inclusive em segundo plano | Enquanto a janela do Mibo está aberta | Enquanto a janela do Mibo está aberta |
| **Leitura de páginas dinâmicas e visualização de documentos** | Edge (já instalado) | Edge, Chrome ou Chromium | Edge, Chrome ou Chromium |
| **Modelo** | Login com o OpenRouter, chave de API de um provedor compatível com a OpenAI ou servidor de modelos local | Igual | Igual |

## Isenção de responsabilidade

O Mibo é um software que você executa no seu próprio computador, fornecido “como está”, sem garantia de qualquer tipo; os autores não se responsabilizam por nenhuma perda decorrente do seu uso. O provedor de modelos que você escolhe recebe o que o Mibo lhe envia de acordo com os termos desse provedor. Os sites e programas em que o Mibo age mantêm os próprios termos, e as suas contas continuam sob sua responsabilidade. Habilidades, servidores MCP e itens recomendados vêm de terceiros; o Mibo não os verifica nem os endossa. Este texto não constitui aconselhamento jurídico.

## Licença

[Apache License 2.0](../../LICENSE). O código de terceiros mantém a própria licença ([NOTICE](../../NOTICE)); os retratos dos personagens estão sob a CC BY-NC-SA 4.0 ([detalhes](../../mibo/static/characters/LICENSE.md)). As mudanças estão listadas no [registro de alterações](../../CHANGELOG.md) (em inglês).

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Versão](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Licença: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)
