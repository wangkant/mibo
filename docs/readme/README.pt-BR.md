<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <b>Português</b> · <a href="README.ru.md">Русский</a></sub></p>

<p align="center"><img src="../../mibo/static/app.png" alt="" width="80" height="80"></p>

<h1 align="center">Mibo</h1>

<p align="center"><b>Um agente de IA pessoal e de código aberto para o seu computador</b></p>

<p align="center">O Mibo cria documentos, organiza arquivos, pesquisa na web e executa tarefas agendadas.<br>No Windows, também trabalha no seu navegador e em outros programas, e mostra na tela onde clicar.</p>

<p align="center"><a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="windows-dark.svg"><img src="windows.svg" alt="Baixar para Windows" height="46"></picture></a>&nbsp;&nbsp;<a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="mac-dark.svg"><img src="mac.svg" alt="Baixar para macOS" height="46"></picture></a></p>

<p align="center"><sub>Windows 10 e 11 · macOS com chip Apple · <a href="#executar-a-partir-do-código-fonte">Linux a partir do código-fonte</a> · Gratuito · Apache License 2.0</sub></p>

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="A janela do Mibo, em inglês. À esquerda, o pedido de uma apresentação com as vendas do quarto trimestre salvas em Documentos e a resposta com o arquivo pronto. À direita, os slides: uma capa, os resultados em números e um gráfico por mês." width="100%"></picture><br><sub>Mibo no Windows, em inglês, com conteúdo de exemplo</sub></p>

## Recursos

**Documentos**<br>
Cria apresentações, documentos do Word, planilhas e gráficos com design próprio, todos editáveis no Office. Amplia apresentações e modelos existentes. Não é preciso ter Office nem Python.

**Arquivos**<br>
Encontra, organiza e edita arquivos do computador. Cada resposta lista as alterações, que podem ser desfeitas.

**Navegador e programas (Windows)**<br>
Preenche formulários, compara páginas e conclui outras tarefas no seu próprio navegador, em que você já fez login, e nos programas instalados. Uma pequena barra no alto da tela mostra a etapa atual e permite parar a qualquer momento. Testado com Edge, Chrome e Firefox.

**Orientação na tela (Windows)**<br>
Mostra onde clicar e o que preencher, com linhas, setas e notas curtas sobre a janela em uso. Você faz cada etapa e pode deixar o restante com o Mibo.

<p align="center"><img src="works-en.webp" alt="O Mibo preenche no navegador o formulário de uma biblioteca para reservar uma sala de reunião. A barra no alto mostra a etapa atual e um botão para parar." width="410"> <img src="shows-en.webp" alt="O Mibo mostra como renovar livros da biblioteca: um círculo em volta do botão “Renew all”, com uma nota curta. A barra no alto permite deixar o restante com o Mibo." width="410"></p>

**Pesquisa na web**<br>
Pesquisa na web, lê páginas e documentos e responde com links para as fontes. Não é preciso ter conta em um serviço de busca.

**Tarefas agendadas**<br>
Executa tarefas nos horários definidos, acompanha mudanças em páginas da web, preços e pastas e entrega os resultados na conversa ou no seu celular.

<p align="center"><img src="files-en.webp" alt="Uma pasta de downloads organizada por tipo: onze arquivos movidos, listados um a um, com a opção de desfazer" width="410"> <img src="schedule-en.webp" alt="Um resumo diário de notícias: a tarefa agendada e o primeiro resultado na manhã seguinte, com links para as fontes" width="410"></p>

**Acesso rápido**<br>
Abre sobre qualquer programa com Ctrl+Alt+Espaço no Windows ou ⌃⇧Espaço no Mac.

**Memória**<br>
Guarda fatos e planos das suas conversas para tarefas futuras. É possível alterá-los ou excluí-los a qualquer momento.

**Habilidades e conectores**<br>
Acrescenta capacidades com habilidades `SKILL.md` e acesso a e-mail, agendas, notas e outros serviços com conectores MCP.

**Agentes e personagens**<br>
Permite criar vários agentes, cada um com suas instruções e conversas. Outros personagens podem ser adicionados como pacotes ou criados com o [kit de design de personagens](../../docs/character-kit/README.md) (em inglês).

## Privacidade e segurança

- **Armazenamento local:** Conversas, memória e logins ficam no seu computador. Não é preciso ter uma conta do Mibo.
- **Envio de dados:** O conteúdo necessário para uma resposta é enviado ao provedor de modelos escolhido. Com um modelo local, ele não sai do seu computador. [Dados e rede](../../.github/SECURITY.md) (em inglês)
- **Revisão de ações:** Ações que apenas leem ou podem ser desfeitas são executadas diretamente. As demais passam antes por uma revisão separada, que recebe o seu pedido e a ação, mas não o texto completo das páginas e dos arquivos lidos.
- **Confirmação:** Pagamentos, exclusões permanentes, mudanças na segurança de uma conta, concessão de acesso, fornecimento de dados pessoais e envios com valor legal exigem a sua confirmação todas as vezes.
- **Credenciais:** O Mibo não digita senhas, códigos de verificação nem dados de pagamento. Essas etapas ficam com você.
- **Desfazer:** Alterações em arquivos podem ser desfeitas por até 30 dias. Os arquivos que não podem ser restaurados são listados.

As revisões são feitas pelo modelo que você escolhe e podem conter erros. No seu navegador, o Mibo pode usar todas as contas em que você fez login e não vê o que uma página envia em segundo plano. Confira o resultado das tarefas importantes. [Permissões e regras de revisão](RULES.pt-BR.md)

## Modelos e custos

O Mibo é gratuito. O uso dos modelos está sujeito aos termos e preços do provedor escolhido.

| Conexão | Custo e requisitos |
|---|---|
| **Chave de API** | Cobrada pelo provedor; é possível definir um limite mensal no Mibo. O aplicativo lista 16 provedores por nome e aceita qualquer outro endereço compatível com a OpenAI. Gemini, Groq, OpenRouter e Zhipu GLM incluem uma cota gratuita. |
| **Login na conta** da OpenAI ou do OpenRouter | OpenAI: exige o ChatGPT Go, Plus, Pro ou Business; o uso conta para os limites do plano. OpenRouter: modelos gratuitos, com 50 solicitações por dia. Uma tarefa pode usar várias solicitações, e alguns provedores guardam os dados recebidos. |
| **Modelo local** no LM Studio ou no Ollama | Gratuito. Exige um comprimento de contexto de 32.000 ou mais. |

Todos os recursos, exceto conversa e pesquisa na web, exigem um modelo com suporte a chamadas de ferramentas.

## Instalação

1. Baixe a [versão mais recente](https://github.com/wangkant/mibo/releases/latest) e abra-a.
   - **Windows**<br>
     O instalador não tem assinatura de código: se o SmartScreen o bloquear, escolha **Mais informações** e depois **Executar assim mesmo**.
   - **macOS**<br>
     Arraste `mibo.app` para Aplicativos. O aplicativo não é notarizado: ao abri-lo pela primeira vez, escolha **Abrir Mesmo Assim** em Ajustes do Sistema › Privacidade e Segurança.
2. Conecte um modelo na primeira tela.
3. Digite uma tarefa, por exemplo, `Organize minha pasta de downloads por tipo`.

As versões são [compiladas a partir deste repositório pelo GitHub Actions](https://github.com/wangkant/mibo/actions/workflows/release.yml). O aplicativo avisa quando há uma versão nova. Seus dados ficam na pasta `mibo`, dentro da sua pasta de usuário, e são mantidos na desinstalação, a menos que você escolha excluí-los.

### Requisitos do sistema

| Plataforma | Requisitos | Navegador, programas e orientação na tela |
|---|---|---|
| **Windows** | Windows 10 ou 11, x64. Sem direitos de administrador. | Compatível |
| **macOS** | Chip Apple | Não compatível |
| **Linux** | Python 3.10–3.14, [a partir do código-fonte](#executar-a-partir-do-código-fonte) | Não compatível |

As tarefas agendadas são executadas enquanto o Mibo está em execução. Uma tarefa perdida é executada uma vez quando o Mibo volta a ficar disponível.

### Executar a partir do código-fonte

<details>
<summary>Instruções para Linux e macOS</summary>

<br>

No Debian e no Ubuntu, instale primeiro os pacotes de sistema necessários:

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Depois, instale e inicie o Mibo:

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

</details>

## Documentação

[Registro de alterações](../../CHANGELOG.md) (em inglês) · [Permissões e regras de revisão](RULES.pt-BR.md) · [Política de segurança e fluxos de dados](../../.github/SECURITY.md) (em inglês)

## Como contribuir

Relate problemas e sugira recursos em [Issues](https://github.com/wangkant/mibo/issues). O ambiente de desenvolvimento e os testes estão descritos no [guia de contribuição](../../.github/CONTRIBUTING.md) (em inglês). Comunique vulnerabilidades de forma privada, como descrito na [política de segurança](../../.github/SECURITY.md) (em inglês).

## Licença

Copyright Qiankang (Kant) Wang. O Mibo é licenciado sob a [Apache License 2.0](../../LICENSE). Os componentes de terceiros mantêm [suas próprias licenças](../../NOTICE), e as ilustrações dos pacotes de personagens são licenciadas sob [CC BY-NC-SA 4.0](../../data/characters/README.md). O Mibo é fornecido “no estado em que se encontra”, sem qualquer garantia. É um projeto independente, sem vínculo com as empresas citadas nesta página.

<a href="https://github.com/wangkant/mibo/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a> <a href="https://github.com/wangkant/mibo/releases/latest"><img src="https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release" alt="Release"></a>
