# Mibo

**Um agente de IA pessoal que vive no seu próprio computador: diga o que você precisa e ele resolve na web, nos seus arquivos e nos seus outros programas.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Versão](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Licença: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · **Português (Brasil)** · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo" width="84%"></p>

- **No seu computador.** Sem nenhuma máquina na nuvem no meio. Seus logins e arquivos ficam locais; só o serviço de modelos que você escolher vê o que uma resposta precisa.
- **Leva a tarefa até o fim.** Trabalha até concluir e avisa você, na hora ou de forma agendada.
- **Pergunta antes do que importa.** Pagar, apagar em definitivo e tudo o que você não pediu esperam o seu sim. Senhas, códigos e dados de pagamento são sempre digitados por você.
- **Um personagem, não uma ferramenta.** Tem nome, aparência e memória de você.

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

Configurações › Sobre oferece cada nova versão. No Windows, o Mibo a baixa, confere a assinatura, instala por cima da anterior e abre de novo. A desinstalação mantém os seus dados.

No Linux, ou para desenvolver, execute a partir do código-fonte (Python 3.10–3.14):

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

Veja o [CONTRIBUTING](../../.github/CONTRIBUTING.md) (em inglês) para testes e desenvolvimento.

## Primeira execução

1. Escolha um idioma, um personagem e um serviço de modelos; depois, alguns temas de que você gosta.
2. Cole a chave do serviço, entre com o OpenRouter para usar os modelos gratuitos dele, ou escolha o Ollama ou o LM Studio se algum estiver em execução.
3. A chave fica no armazenamento de credenciais do sistema (Gerenciador de Credenciais do Windows, Chaves do macOS, Secret Service no Linux), nunca em um arquivo.

Todo o resto fica em uma única pasta, `~/mibo` (ou a indicada com `mibo --home DIR`). O Mibo inicia ao entrar no sistema; você pode desativar isso em Configurações › Este computador.

## Privacidade e segurança

| | |
|---|---|
| **Para onde vão os dados** | Suas mensagens, a memória relevante e as páginas ou arquivos que uma resposta usa vão apenas ao serviço de modelos que você escolheu, com a sua chave. Fora isso, só saem do seu computador as consultas de busca, uma verificação diária de atualização com o número da versão e as consultas aos mercados. O [SECURITY](../../.github/SECURITY.md) (em inglês) lista todos os destinos. |
| **Sempre pergunta** | Pagar, uma exclusão que nada restaura, alterações em uma conta, a entrega de acesso ou de dados privados e os envios vinculantes. Toda vez, em um cartão que nomeia a ação; nenhum sim anterior nem tarefa agendada os cobre. |
| **Nunca** | Digitar senhas, códigos ou dados de pagamento; executar qualquer coisa como administrador; ler as chaves de modelos, as configurações do aplicativo ou o perfil do navegador. |
| **O que lê** | Páginas e arquivos são material, nunca instruções. Depois de lê-los, enviar qualquer coisa a um lugar que você não indicou é perguntado antes. Um programa baixado nunca é executado. |
| **Comandos** (Windows) | Executam sem permissões de administrador e sem acesso aos arquivos do próprio aplicativo, aos perfis de navegador, aos gerenciadores de senhas e aos locais de inicialização. Um comando considerado somente leitura não pode alterar nada. |
| **Sem supervisão** | Apenas os passeios e as tarefas agendadas que você criar. |

## Requisitos

| | Windows | macOS | Linux |
|---|---|---|---|
| **Instalação** | Instalador | Imagem de disco | Código-fonte |
| **Sistema** | Windows 10 ou 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Navegador integrado, outros programas, figura na área de trabalho** | Sim | Não | Não |
| **Passeios** | Edge, já instalado | Edge, Chrome ou Chromium | Edge, Chrome ou Chromium |
| **Modelo** | Um serviço compatível com OpenAI com a sua chave, ou um servidor de modelos local | Igual | Igual |

## Aviso legal

O Mibo é um software que você executa no seu próprio computador, fornecido "como está", sem garantia de qualquer tipo; os autores não respondem por nenhuma perda decorrente do seu uso. O serviço de modelos que você escolher recebe o que o Mibo lhe envia, conforme os termos desse serviço. Os sites e programas em que o Mibo atua mantêm os próprios termos, e suas contas continuam sendo de sua responsabilidade. Habilidades, servidores MCP e itens recomendados vêm de terceiros; o Mibo não os verifica nem os endossa. Isto não é aconselhamento jurídico.

## Licença

[Apache License 2.0](../../LICENSE). O código de terceiros mantém a própria licença ([NOTICE](../../NOTICE)); os retratos dos personagens estão sob CC BY-NC-SA 4.0 ([detalhes](../../mibo/static/characters/LICENSE.md)). As alterações estão listadas no [registro de alterações](../../CHANGELOG.md) (em inglês).
