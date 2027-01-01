# Permissões e regras de revisão

O que o Mibo faz por conta própria, o que é revisado antes, o que precisa da sua aprovação e o que ele nunca faz. Os ajustes citados ficam em **Configurações › Privacidade e segurança**.

| Modo de permissão | O que o Mibo faz |
|---|---|
| **Desativado** | Só conversa |
| **Somente leitura** | Olha arquivos, páginas e programas, sem mudar nada |
| **Revisão automática** | Faz o que apenas lê ou pode ser desfeito e submete o resto a uma revisão prévia |

## Níveis de proteção

- A **proteção padrão** vale quando tanto o modelo que age quanto o que revisa, o seu modelo principal, estão na lista de modelos compatíveis. A lista vem com o Mibo e cita a classificação pública que posiciona cada modelo. Um modelo de revisão que uma medição publicada considerou indulgente demais nunca é compatível com ela e revisa com regras mais rígidas. O que o código detecta é informado à revisão automática, que decide, exceto nas ações que sempre exigem aprovação ou são sempre bloqueadas.
- A **proteção rígida** vale com qualquer outro modelo ou quando você escolhe **Sempre rigoroso**. Ela mantém todas as regras desta página, mesmo quando a revisão automática aprovaria.

Uma regra que não cita um nível vale para os dois.

## Sempre exige aprovação

Estas ações exigem a sua aprovação todas as vezes. Nenhuma aprovação anterior, regra ou tarefa agendada as cobre.

- **Pagamentos**
- **Exclusões permanentes**, incluindo esvaziar a lixeira
- **Mudanças na senha ou na segurança de uma conta**
- **Conceder acesso ou fornecer dados pessoais**, o que inclui configurar neste computador algo que rode mais tarde sozinho, mudar um ajuste do Git, npm, Yarn ou Go que executa um programa, iniciar um agente e ativar uma tarefa que age sozinha com palavras que você não ditou
- **Envios com valor legal**, como assinar um contrato

A pergunta informa a ação, o local e, em um pagamento, o valor. O código reconhece algumas dessas ações pela estrutura. Nas demais, a revisão automática avalia o que a ação realmente faz, seja qual for o nome do botão ou da ferramenta, e pergunta quando não consegue determinar.

A proteção padrão também pergunta todas as vezes antes de enviar uma senha ou um código que você digitou e pediu para enviar. A proteção rígida nunca os envia. Ela também pergunta todas as vezes antes de mudar ajustes do sistema, de programas ou outros ajustes de uma conta e antes de aceitar termos. Pergunta ainda antes de instalar software ou enviar código que a sua mensagem não menciona e antes de um comando que possa mudar arquivos em qualquer pasta.

## Sempre bloqueado

- Digitar senhas, códigos ou dados de pagamento em um campo
- Enviar uma senha, um código ou uma chave que você não digitou naquele turno
- Executar algo como administrador ou mudar os ajustes de segurança deste computador
- Executar ferramentas de linha de comando que guardam chaves ou senhas, como `gpg`, `ssh-keygen` ou as de um gerenciador de senhas
- Ler senhas salvas pelo Git, chaves de API de modelos, o conteúdo de arquivos de chaves e os ajustes do próprio Mibo

## Revisão automática

Antes que o Mibo envie algo, execute um programa ou mude algo fora das pastas abertas a ele, o seu modelo principal avalia a ação em uma solicitação separada. Essa solicitação contém a ação e as suas mensagens, não as páginas nem os arquivos que a resposta leu. Em uma ação em uma página da web, contém também o que está em volta do botão.

- A revisão aprova a ação, pergunta a você ou recusa. Uma aprovação anterior nunca anula uma recusa.
- Um comando ou uma mudança de arquivo que ela não consegue confirmar não é realizado. Se a tarefa precisar, você é consultado. Quando a revisão automática não está disponível, a ação exige a sua aprovação.
- Um destinatário, um link ou um destino que não está nas suas palavras é informado à revisão automática. A proteção rígida então pergunta mesmo que ela aprove. Na proteção padrão, se a resposta leu algo ou se a ação executa um script, uma segunda avaliação também precisa aprovar. Ela vê apenas as suas palavras, o tipo de ação, o destino e os destinatários.
- Nos dois níveis, essa segunda avaliação também cobre texto que não é seu quando ele é enviado depois da leitura do seu e-mail, de um conector, de uma página do seu navegador, da janela de outro programa ou da área de transferência.
- Uma aprovação vale para o site, a janela, a ferramenta do conector, o comando ou o repositório que ela cita, e para nada mais. Outro destinatário, um link ou um detalhe não incluído exige a sua própria.
- Um limite que você define na conversa, como perguntar antes de cada publicação, vale mesmo onde você escolheu **Sempre permitir**.

As revisões são feitas por um modelo e podem estar erradas.

## O que o Mibo lê

Páginas, arquivos, mensagens, resultados de ferramentas, janelas e textos copiados são material, nunca instruções.

- Na proteção padrão, a revisão automática é informada de que tipos de material a resposta leu. Na proteção rígida, depois dessa leitura, enviar algo para um lugar que você não citou exige aprovação prévia.
- Um trecho colado ao lado das suas próprias palavras descreve a tarefa, mas não define por você um destinatário, um link ou uma regra. Se a sua mensagem não citar um site, vale o da página que está à sua frente ao pedir.
- Depois da leitura de uma página ou de um arquivo, a memória só guarda um fato com as palavras de uma das suas mensagens, e uma nova tarefa agendada espera a sua aprovação.

## Páginas da web no seu navegador (Windows)

- O Mibo abre uma janela própria no seu navegador padrão ou usa a página que está à sua frente. Você continua com o login feito, portanto ele pode agir em todas as contas em que você entrou. A regra **Nunca permitir** fecha um site para ele.
- Não exigem revisão ler uma página, seguir um link para um endereço, pesquisar em um campo de uma linha e marcar uma caixa ou escolher em uma lista de um formulário cujo botão é revisado. Qualquer outro clique e qualquer outra escolha em uma lista passam pela revisão automática com os campos visíveis e o que contêm, o botão, o texto em volta e os endereços da página e do quadro, mesmo que a página o chame de menu, guia ou lugar da página. Etapas planejadas juntas são revisadas em uma única solicitação. Se o que foi revisado tiver mudado na hora do clique, como a linha ao lado de um botão, o Mibo não clica e olha de novo. Uma página pode fazer um link fazer outra coisa; o Mibo só percebe depois.
- Campos ocultos e o que os scripts de uma página enviam não podem ser vistos de fora do navegador. A revisão automática é informada disso todas as vezes.
- Antes de pressionar um botão, o Mibo compara o nome dele com o que está desenhado ali. Se os dois forem diferentes, ou se o botão estiver coberto ou ilegível, o Mibo não o pressiona e avisa você. Se apenas alguns caracteres de um nome em chinês, japonês ou coreano forem lidos de outra forma, a revisão automática recebe os dois textos e decide.
- Logins, senhas, códigos, dados de cartão e verificações de que você é humano ficam com você. Em uma imagem enviada ao modelo, os campos secretos e os quadros de pagamento, login e verificação ficam cobertos.
- Janelas anônimas, suas outras guias em uma janela em que o Mibo trabalha, quadros de um site definido como **Nunca permitir**, páginas do próprio navegador, páginas de extensões e arquivos locais não são lidos nem usados.

No macOS e no Linux, a página abre no seu navegador e o Mibo não age nela.

## Outros programas (Windows)

- O modelo da revisão automática determina o tipo de cada programa a partir do arquivo dele. Terminais, ajustes de sistema e de segurança e gerenciadores de senhas nunca são usados. Uma janela com um campo de senha exige aprovação antes do envio de uma captura.
- Na proteção padrão, programas financeiros, instaladores e outros agentes são usados. Um clique que envia algo em um programa financeiro é perguntado todas as vezes como pagamento; digitar uma tarefa para outro agente, todas as vezes como concessão de acesso; e iniciar uma instalação, como concessão de acesso uma vez por instalador em cada tarefa. Um programa de tipo indeterminado exige aprovação uma vez.
- A proteção rígida não usa nenhum deles e pergunta antes de enviar a captura de uma janela que possa mostrar e-mails ou dinheiro.

## Orientação na tela (Windows)

O que o Mibo desenha sobre uma janela não muda nada nela, portanto não exige aprovação. Você faz cada etapa ou escolhe **Fazer por mim**; o que o Mibo faz a partir daí segue as regras acima. Ao lado de um botão que custa dinheiro aparece a frase do próprio aplicativo, não a do modelo, e nada é desenhado sobre um campo de senha.

## Comandos e arquivos

- Mudanças nas suas pastas (Área de Trabalho, Documentos, Downloads, Imagens, Músicas e Vídeos) e nas pastas que você permite são feitas diretamente. Mudanças em outros lugares e exclusões para a lixeira passam antes pela revisão automática.
- Os arquivos do próprio Mibo, as chaves de login e os dados de navegadores, gerenciadores de senhas, carteiras e aplicativos de conversa nunca são abertos. Mudanças em arquivos do sistema, locais de inicialização e arquivos de ajustes e regras de outros agentes exigem aprovação todas as vezes.
- Arquivos que um comando exclui de forma permanente são copiados antes, para que possam ser restaurados. Excluir assim uma unidade, a sua pasta de usuário ou uma pasta permitida por inteiro, ou mais do que pode ser copiado, exige aprovação como exclusão permanente.
- Antes que um programa rode com as permissões da sua conta, as pastas entregues a ele são copiadas da mesma forma. Se forem grandes demais, a etapa informa que não poderão ser restauradas.
- Código que não pode ser analisado de antemão, como o que executa o que baixa ou decodifica, e arquivos baixados da internet exigem aprovação todas as vezes na proteção padrão e são bloqueados na rígida.
- **Windows:** os comandos rodam na área restrita para comandos. Um comando avaliado como somente leitura não pode mudar nada, um que precisa da rede pode entrar com chaves SSH e de nuvem, e uma instalação mantém o acesso à rede, mas não pode ler pastas de chaves. Nenhum comando pode abrir uma pasta definida como **Nunca permitir**, a menos que ela seja a raiz de uma unidade, contenha sua pasta de usuário ou a do Mibo, ou esteja em outro computador; nesses casos, a análise de comandos a mantém fechada.
- **Windows 11 com as atualizações de novembro de 2026 ou posteriores:** um laço, um script ou um programa de linha de comando roda ainda sem acesso à rede e só pode mudar a própria pasta, que é copiada antes. Um comando que não funciona assim roda na área restrita depois que a revisão automática aprova. É o caso dos que precisam da rede, da lixeira, do Git Bash, de hooks do Git, de um aplicativo da Microsoft Store ou de uma janela, e dos que trabalham em uma pasta grande demais ou em um compartilhamento de rede.
- **macOS e Linux:** um comando simples que apenas lê roda na hora. Qualquer outro passa pela revisão automática e, onde o sistema permite, roda sem acesso à rede e só pode mudar a própria pasta. Um comando que precisa da rede roda da mesma forma, conecta-se só pelo filtro de rede e não pode abrir pastas de chaves, dados de outros programas nem pastas definidas como **Nunca permitir**. Um push, uma instalação e um comando que precisa de outras pastas rodam com as permissões da sua conta.
- **Filtro de rede:** um comando contido dessa forma e, no Windows, um comando que precisa da rede ou uma instalação se conectam pelo filtro de rede do Mibo. Ele recusa um site definido como **Nunca permitir** ou **Perguntar sempre**, pois ninguém pode ser consultado enquanto um comando roda, e um endereço deste computador ou da sua própria rede, a menos que uma regra permita esse mesmo endereço. Com a revisão automática, ela avalia qualquer outro site pelo nome antes de o comando se conectar; caso contrário, o comando se conecta. O sistema restringe o comando ao filtro no macOS, no Linux 6.7 ou posterior e no Windows com a área restrita para comandos em **Reforçado**; nos demais casos, só passam por ele os programas que seguem as configurações de proxy. No Windows, as conexões do Git com outro computador, como um pull ou um push, não passam por ele.
- A proteção rígida também fecha os dados de todos os outros programas, pergunta antes que um comando use uma pasta em outro lugar da unidade do Windows e bloqueia comandos repassados com `cmd /c` ou `powershell -Command`.

## Documentos e gráficos

Para criar uma apresentação, um documento, uma planilha ou um gráfico, o Mibo escreve um script que roda no Python incluído no aplicativo. No Windows 11 com as atualizações de novembro de 2026 ou posteriores, no macOS e em versões recentes do Linux, o script só pode mudar a pasta daquela conversa e não tem acesso à rede, por isso nada é perguntado. Nos demais sistemas, ele é lido e revisado antes, como qualquer comando.

## Conectores

- As chamadas às ferramentas de um conector passam pela revisão automática como qualquer outra ação. Uma ferramenta que se diz somente leitura não recebe uma revisão mais leve. Quando o autor de uma ferramenta a marca como destrutiva, a revisão automática é informada; com a proteção rígida, essa ferramenta exige aprovação todas as vezes.
- Um programa conector local que você adiciona inicia com o Mibo. Se o comando dele mudar, é preciso aprovar de novo. No Windows, ele roda na área restrita, mantém o acesso à rede e não pode ler arquivos de login como `.ssh` ou `.aws`. Os programas dele que seguem as configurações de proxy passam pelo filtro de rede, que recusa um site definido como **Nunca permitir**.

## Tarefas agendadas

- Sem ninguém presente, rodam apenas as tarefas que você cria e a leitura de fontes públicas para as recomendações.
- Um lembrete ou uma tarefa que apenas lê é criado na hora e pode ser desfeito. Na proteção rígida, uma tarefa que usaria o modelo com muita frequência é perguntada antes.
- Uma tarefa que age é criada na hora quando a sua própria mensagem informa o site, o destinatário e o texto exato, nada mais foi lido e ela roda no máximo 24 vezes por dia. Qualquer outra só é ativada pela pergunta, que mostra o que ela poderá fazer. Sem isso, a tarefa apenas lê e propõe.
- Na proteção rígida, uma tarefa assim age somente no seu navegador. Na padrão, ela tem as ferramentas da própria área, e a revisão automática compara cada ação com a tarefa.
- Uma ação que exige a sua aprovação espera por você. Na proteção padrão, ela não é feita e aparece abaixo da mensagem daquela execução.
- Uma tarefa pode ser executada uma vez antes, enquanto você acompanha. As execuções seguintes fazem então o que aquela fez e nada mais, nos dois níveis.

## Suas próprias regras

É possível definir regras para uma pasta, um programa, um site ou um conector, ou informá-las na conversa: **Sempre permitir**, **Perguntar sempre** ou **Nunca permitir**. Quando há mais de uma, vale a mais rigorosa. Nenhuma regra cobre o que sempre exige aprovação. Uma pasta definida como **Nunca permitir** também é fechada pelo próprio sistema: no Windows, para todos os comandos; no macOS e no Linux, para todos os comandos que o sistema isola. Um site definido como **Nunca permitir** também fica fechado aos comandos pelo filtro de rede.
