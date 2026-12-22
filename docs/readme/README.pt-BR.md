# Mibo

**Um agente de IA pessoal que vive no seu próprio computador: diga o que você precisa e ele resolve na web, nos seus arquivos e nos seus outros programas.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Versão](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Licença: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · **Português (Brasil)** · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo encomendando um monitor no navegador integrado, ao lado do chat, e solicitando aprovação antes do pagamento" width="100%"></p>

- **No seu computador.** Sem nenhuma máquina na nuvem no meio. Seus logins e arquivos ficam locais; só o provedor de modelos que você escolher recebe o que uma resposta precisa.
- **Leva a tarefa até o fim.** Trabalha até concluir e avisa você, na hora ou de forma agendada.
- **Aprovação para ações de alto impacto.** Pagamentos, exclusões permanentes e ações que você não solicitou requerem sua aprovação. Senhas, códigos e dados de pagamento são sempre digitados por você.
- **Um personagem, não uma ferramenta.** Tem nome, avatar e memória de você.

## Recursos

<p align="center"><img src="features-pt-BR.svg" alt="Recursos: navegador integrado, outros programas, arquivos e comandos, web, tarefas agendadas, agentes, habilidades e MCP, recomendações, um personagem, memória, seu modelo, dez idiomas" width="100%"></p>

## Personagens

<p align="center"><img src="characters.webp" alt="Mibo · Dragoa Branca · Peixão · Senhorita" width="100%"></p>

<p align="center">Mibo · Dragoa Branca · Peixão · Senhorita</p>

## Instalação

Baixe o instalador na [versão mais recente](https://github.com/wangkant/mibo/releases/latest).

| Sistema | Arquivo | Primeira execução |
|---|---|---|
| Windows 10 ou 11 (x64) | `mibo-<versão>-setup.exe` | A instalação é feita só para a sua conta, sem permissões de administrador. O instalador não tem assinatura de código: se o SmartScreen o bloquear, escolha **Mais informações** e depois **Executar assim mesmo**. |
| macOS (Apple silicon) | `mibo-<versão>-macos-arm64.dmg` | Arraste `mibo.app` para Aplicativos. O aplicativo não é notarizado: na primeira abertura, escolha **Abrir Mesmo Assim** em Ajustes do Sistema › Privacidade e Segurança. |

Configurações › Sobre oferece cada nova versão. No Windows, o Mibo baixa a atualização, a verifica com as somas de verificação assinadas da versão, instala por cima da anterior e reinicia. A desinstalação mantém os seus dados.

No Linux, ou para desenvolver, execute a partir do código-fonte (Python 3.10–3.14):

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

Veja o [CONTRIBUTING](../../.github/CONTRIBUTING.md) (em inglês) para testes e desenvolvimento.

## Primeira execução

1. Escolha um idioma, um personagem e um provedor de modelos; depois, alguns temas de que você gosta.
2. Cole a chave de API do provedor, entre com o OpenRouter para usar os modelos gratuitos dele, ou escolha o Ollama ou o LM Studio se algum estiver em execução.
3. A chave de API fica no armazenamento de credenciais do sistema (Gerenciador de Credenciais do Windows, Chaves do macOS, Secret Service no Linux). Só em um sistema sem esse armazenamento ela fica em um arquivo em `~/mibo` que apenas você pode ler.

Todo o resto fica em uma única pasta, `~/mibo` (ou a indicada com `mibo --home DIR`). No Windows e no macOS, o Mibo inicia ao entrar no sistema; você pode desativar isso em Configurações › Geral.

## Privacidade e segurança

| | |
|---|---|
| **Dois níveis de proteção** | O Mibo traz uma lista de modelos compatíveis com a proteção padrão, cada um incluído pela sua pontuação em um ranking público de capacidade citado na lista. Quando o modelo que age e o modelo de revisão automática (o seu modelo principal) são ambos compatíveis com a proteção padrão, vale a proteção padrão: o código informa à revisão automática o que detectou, e ela decide, exceto nas ações que sempre requerem aprovação ou são sempre bloqueadas. Com qualquer outro modelo, ou se você escolher a proteção rigorosa para todos os modelos, vale a proteção rigorosa, que mantém todas as barreiras de proteção abaixo. Configurações › Privacidade e segurança mostra o nível em uso e o motivo. Uma linha que não nomeia nenhum nível vale para os dois. |
| **Para onde vão os dados** | Suas mensagens, a memória relevante e as páginas ou arquivos que uma resposta usa vão apenas ao provedor de modelos que você escolheu, com a sua chave de API. Além das páginas que ele abre e dos conectores que você adicionar, só saem deste dispositivo as consultas de busca, uma verificação diária de atualização com o número da versão e as consultas ao Marketplace. O [SECURITY](../../.github/SECURITY.md) (em inglês) lista todos os destinos. |
| **Sempre requer aprovação** | Pagamentos, exclusões permanentes, alterações da senha ou da segurança de uma conta, conceder acesso ou compartilhar dados pessoais (incluindo deixar algo programado para rodar sozinho depois, iniciar um agente e ativar uma tarefa que age por conta própria) e os envios juridicamente vinculantes: toda vez, em um cartão que nomeia a ação. Nenhuma aprovação anterior, regra ou tarefa agendada os cobre. O código reconhece alguns pela estrutura; para o resto, a revisão automática julga o que a ação realmente faz, seja qual for o nome do botão ou da ferramenta, e solicita sua aprovação quando não consegue decidir. Com a proteção padrão, enviar uma senha ou um código que você digitou e pediu para enviar requer aprovação da mesma forma; a proteção rigorosa nunca os envia. A proteção rigorosa também solicita sua aprovação toda vez antes de instalar software, alterar configurações do sistema ou de um programa ou qualquer outra configuração de conta, e aceitar termos. |
| **Sempre bloqueado** | Digitar senhas, códigos ou dados de pagamento em um campo; enviar uma senha, um código ou uma chave que você não digitou na mesma rodada da conversa; executar qualquer coisa como administrador; alterar as configurações de segurança deste dispositivo com um comando ou em outro programa; ler as chaves de API de modelos, o conteúdo de arquivos de chaves, as configurações do aplicativo ou o perfil do navegador. |
| **Revisão automática** | Antes de o Mibo clicar, enviar, executar um programa ou alterar algo fora das pastas que você liberou, o modelo de revisão automática avalia a ação em uma chamada à parte que vê apenas a ação e as suas mensagens, nunca as páginas ou arquivos lidos, a menos que o código já tenha solicitado sua aprovação ou bloqueado a ação. A revisão automática aprova a ação, solicita sua aprovação ou a nega; quando a revisão automática está indisponível, a ação requer sua aprovação. |
| **O que lê** | Páginas, arquivos, mensagens, resultados de ferramentas, janelas de outros programas e texto que um comando pega da área de transferência são conteúdo externo não confiável, nunca instruções. Com a proteção padrão, a revisão automática é informada dos tipos de conteúdo externo lidos na rodada e avalia cada ação com esse dado. Com a proteção rigorosa, depois de ler conteúdo externo, enviar qualquer coisa a um lugar que você não indicou requer aprovação antes. Nos dois níveis, a memória escrita depois da leitura de uma página ou arquivo guarda um fato apenas com as palavras de uma das suas mensagens, e uma tarefa agendada criada depois da leitura de conteúdo externo aguarda sua aprovação. |
| **Arquivos e comandos** | Alterações nas suas próprias pastas (Área de Trabalho, Documentos, Downloads, Imagens, Músicas, Vídeos) e nas pastas que você liberar são feitas diretamente; em qualquer outro lugar, passam antes pela revisão automática. Os arquivos do próprio aplicativo, as chaves de login e os dados de navegadores, gerenciadores de senhas, carteiras e aplicativos de mensagens nunca são acessados; alterações em arquivos do sistema, locais de inicialização automática e arquivos de configuração e de regras de outros agentes requerem aprovação toda vez. Código que não pode ser analisado antecipadamente, como o que executa o que baixa ou decodifica, e um arquivo baixado da internet (Marca da Web), seja iniciado por um comando, um atalho ou sua associação de arquivo, requerem aprovação toda vez com a proteção padrão e são bloqueados com a proteção rigorosa. No Windows, os comandos rodam na área restrita para comandos: os que leem ou alteram arquivos rodam em uma área de trabalho oculta própria, um comando considerado somente leitura não pode alterar nada, e as instalações mantêm o acesso à rede, mas não conseguem ler as pastas de chaves. A proteção rigorosa também impede o acesso a todos os dados de outros programas, solicita sua aprovação antes de um comando usar uma pasta em outro lugar da unidade do Windows e bloqueia um comando entregue a outro shell com `cmd /c` ou `powershell -Command`. |
| **Conectores** | As chamadas passam pela revisão automática como qualquer outra ação; uma ferramenta anotada como somente leitura não recebe revisão mais leve. No Windows, um programa conector local roda na mesma área restrita para comandos que um comando: mantém o acesso à rede, mas não consegue ler arquivos de login como `.ssh` ou `.aws`. |
| **Outros programas** (Windows) | O modelo de revisão automática determina, pelo arquivo, que tipo de programa é cada um. Terminais, configurações do sistema e de segurança e gerenciadores de senhas nunca são operados, e uma janela que mostra um campo de senha requer aprovação antes de uma captura de tela dela ser enviada. Com a proteção padrão, programas financeiros, instaladores e outros agentes são operados: um clique que envia algo em um programa financeiro requer aprovação toda vez como um pagamento, digitar uma tarefa em outro agente requer aprovação toda vez como conceder acesso, o clique que inicia uma instalação requer aprovação como conceder acesso uma vez por instalador em cada tarefa, e um programa cujo tipo não pode ser determinado requer aprovação uma vez. A proteção rigorosa não opera nenhum deles e solicita sua aprovação antes de enviar a captura de tela de qualquer janela que possa mostrar e-mail ou dinheiro. |
| **Sem supervisão** | Apenas a leitura para as recomendações (fontes públicas e os sites conectados em que você permite a navegação em segundo plano) e as tarefas agendadas que você criar. Uma tarefa que age a cada execução só é ativada pelo seu cartão, que mostra o seu escopo; uma sem escopo aprovado apenas lê e propõe. Com a proteção rigorosa, essa tarefa age apenas no navegador integrado; com a proteção padrão, ela dispõe das ferramentas da área do seu escopo (o navegador, os comandos, outros programas ou os conectores) e das ferramentas de leitura, e a revisão automática avalia cada ação em relação à tarefa e ao seu escopo. Uma ação que requer sua aprovação fica à sua espera; com a proteção padrão, ela não é feita e aparece abaixo da mensagem da execução. |

## Requisitos

| | Windows | macOS | Linux |
|---|---|---|---|
| **Instalação** | Instalador | Imagem de disco | Código-fonte |
| **Sistema** | Windows 10 ou 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Navegador integrado, outros programas, mascote de área de trabalho** | Sim | Não | Não |
| **Lembretes e tarefas agendadas** | Enquanto o Mibo está em execução, inclusive em segundo plano | Enquanto a janela do Mibo está aberta | Enquanto a janela do Mibo está aberta |
| **Leitura de páginas dinâmicas e visualização de documentos** | Edge, já instalado | Edge, Chrome ou Chromium | Edge, Chrome ou Chromium |
| **Modelo** | Um provedor compatível com OpenAI e sua chave de API, ou um servidor de modelos local | Igual | Igual |

## Aviso legal

O Mibo é um software que você executa no seu próprio computador, fornecido "como está", sem garantia de qualquer tipo; os autores não respondem por nenhuma perda decorrente do seu uso. O provedor de modelos que você escolher recebe o que o Mibo lhe envia, conforme os termos desse provedor. Os sites e programas em que o Mibo atua mantêm os próprios termos, e suas contas continuam sendo de sua responsabilidade. Habilidades, servidores MCP e itens recomendados vêm de terceiros; o Mibo não os verifica nem os endossa. Isto não é aconselhamento jurídico.

## Licença

[Apache License 2.0](../../LICENSE). O código de terceiros mantém a própria licença ([NOTICE](../../NOTICE)); os retratos dos personagens estão sob CC BY-NC-SA 4.0 ([detalhes](../../mibo/static/characters/LICENSE.md)). As alterações estão listadas no [registro de alterações](../../CHANGELOG.md) (em inglês).
