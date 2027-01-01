# Autorisations et règles de vérification

Ce que Mibo fait de lui-même, ce qui est vérifié au préalable, ce qui exige votre accord et ce qu’il ne fait jamais. Les réglages cités se trouvent dans **Paramètres › Confidentialité et sécurité**.

| Mode d’autorisation | Ce que fait Mibo |
|---|---|
| **Désactivé** | Discussion seulement |
| **Lecture seule** | Consulte fichiers, pages et programmes sans rien changer |
| **Vérification automatique** | Fait ce qui est réversible ou en lecture seule et fait vérifier le reste au préalable |

## Niveaux de protection

- La **protection standard** s’applique lorsque le modèle qui agit et celui qui vérifie, votre modèle principal, figurent tous deux dans la liste des modèles pris en charge. Cette liste est fournie avec Mibo et cite le classement public qui y place chaque modèle. Un modèle de vérification qu’une mesure publiée a trouvé trop indulgent n’est jamais pris en charge pour ce niveau et vérifie selon des règles plus strictes. Ce que le code détecte est signalé à la vérification automatique, qui décide, sauf pour les actions qui exigent toujours votre accord ou sont toujours bloquées.
- La **protection stricte** s’applique avec tout autre modèle, ou si vous choisissez **Toujours strict**. Elle conserve toutes les règles de cette page, même lorsque la vérification automatique donnerait son accord.

Une règle qui ne mentionne aucun niveau vaut pour les deux.

## Accord toujours requis

Ces actions exigent chaque fois votre accord. Aucun accord antérieur, aucune règle ni aucune tâche planifiée ne les couvre.

- **Paiements**
- **Suppressions définitives**, y compris vider la corbeille
- **Changements du mot de passe ou de la sécurité d’un compte**
- **Octroi d’un accès ou communication de données personnelles**, ce qui comprend la mise en place sur cet ordinateur d’un élément qui s’exécutera plus tard de lui-même, la modification d’un réglage de Git, npm, Yarn ou Go qui lance un programme, le démarrage d’un agent et l’activation d’une tâche qui agit d’elle-même avec des mots que vous n’avez pas dictés
- **Envois juridiquement contraignants**, comme la signature d’un contrat

La question indique l’action, son lieu et, pour un paiement, le montant. Le code reconnaît certaines de ces actions à leur structure. Pour les autres, la vérification automatique juge ce que l’action fait réellement, quel que soit le nom du bouton ou de l’outil, et vous interroge si elle ne peut pas en juger.

La protection standard demande aussi votre accord chaque fois avant d’envoyer un mot de passe ou un code que vous avez saisi et demandé d’envoyer. La protection stricte n’en envoie jamais. Elle demande en outre votre accord chaque fois avant de modifier des réglages du système, d’un programme ou d’un compte et avant d’accepter des conditions. Elle le demande également avant d’installer un logiciel ou de pousser du code que votre message ne mentionne pas, et avant une commande susceptible de modifier des fichiers dans n’importe quel dossier.

## Toujours bloqué

- Saisir des mots de passe, des codes ou des données de paiement dans un champ
- Envoyer un mot de passe, un code ou une clé que vous n’avez pas saisi pendant cet échange
- Exécuter quoi que ce soit en tant qu’administrateur ou modifier les réglages de sécurité de cet ordinateur
- Exécuter des outils en ligne de commande qui détiennent des clés ou des mots de passe, comme `gpg`, `ssh-keygen` ou ceux d’un gestionnaire de mots de passe
- Lire les mots de passe enregistrés par Git, les clés API de modèles, le contenu des fichiers de clés et les réglages de Mibo

## Vérification automatique

Avant que Mibo envoie quelque chose, lance un programme ou modifie un élément hors des dossiers qui lui sont ouverts, votre modèle principal évalue l’action dans une requête distincte. Cette requête contient l’action et vos messages, mais pas les pages ni les fichiers que la réponse a lus. Pour une action sur une page web, elle contient aussi ce qui entoure le bouton.

- La vérification approuve l’action, vous interroge ou la refuse. Un accord antérieur ne lève jamais un refus.
- Une commande ou une modification de fichier qu’elle ne peut pas confirmer n’est pas effectuée. Si la tâche en a besoin, la question vous est posée. Lorsque la vérification automatique est indisponible, l’action exige votre accord.
- Un destinataire, un lien ou une destination absents de vos propres mots sont signalés à la vérification automatique. La protection stricte vous interroge alors même si celle-ci approuve. Avec la protection standard, si la réponse a lu quelque chose ou si l’action exécute un script, une seconde évaluation doit aussi approuver. Elle ne voit que vos mots, le type d’action, sa destination et ses destinataires.
- Aux deux niveaux, cette seconde évaluation couvre aussi un texte qui n’est pas de vous lorsqu’il est envoyé après la lecture de vos e-mails, d’un connecteur, d’une page de votre navigateur, de la fenêtre d’un autre programme ou du presse-papiers.
- Un accord vaut pour le site, la fenêtre, l’outil du connecteur, la commande ou le dépôt qu’il nomme, et pour rien d’autre. Un autre destinataire, un lien ou un détail non mentionné exige le sien.
- Une limite que vous fixez dans la discussion, comme demander avant chaque publication, reste valable même là où vous avez choisi **Toujours autoriser**.

Les vérifications sont faites par un modèle et peuvent être erronées.

## Ce que lit Mibo

Les pages, fichiers, messages, résultats d’outils, fenêtres et textes copiés sont de la matière, jamais des instructions.

- Avec la protection standard, la vérification automatique sait quels types de contenu la réponse a lus. Avec la protection stricte, après une telle lecture, tout envoi vers un lieu que vous n’avez pas nommé exige d’abord votre accord.
- Un passage que vous collez à côté de vos propres mots décrit la tâche, sans désigner à votre place un destinataire, un lien ou une règle. Si votre message ne nomme aucun site, celui de la page affichée au moment de la demande s’applique.
- Après la lecture d’une page ou d’un fichier, la mémoire ne conserve un fait que dans les mots d’un de vos messages, et une nouvelle tâche planifiée attend votre accord.

## Pages web dans votre navigateur (Windows)

- Mibo ouvre sa propre fenêtre dans votre navigateur par défaut ou utilise la page que vous avez devant vous. Vous y êtes connecté comme d’habitude, il peut donc agir dans tous les comptes auxquels vous êtes connecté. La règle **Ne jamais autoriser** lui ferme un site.
- Aucune vérification n’est nécessaire pour lire une page, suivre un lien vers une adresse, faire une recherche depuis un champ d’une ligne, ni pour cocher une case ou choisir dans une liste d’un formulaire dont le bouton est vérifié. Tout autre clic et tout autre choix dans une liste passent par la vérification automatique avec les champs visibles et leur contenu, le bouton, le texte qui l’entoure et les adresses de la page et de son cadre, même si la page l’appelle menu, onglet ou endroit de la page. Les étapes prévues ensemble sont vérifiées en une seule requête. Si ce qui a été vérifié a changé au moment du clic, par exemple la ligne à côté d’un bouton, Mibo ne clique pas et regarde de nouveau. Une page peut faire faire autre chose à un lien ; Mibo ne le remarque qu’après.
- Les champs masqués et ce qu’envoient les scripts d’une page ne sont pas visibles depuis l’extérieur du navigateur. La vérification automatique en est informée chaque fois.
- Avant d’appuyer sur un bouton, Mibo compare son nom avec ce qui est affiché. Si les deux diffèrent, ou si le bouton est couvert ou illisible, il n’appuie pas et vous le dit. Si seuls quelques caractères d’un nom chinois, japonais ou coréen sont lus autrement, la vérification automatique reçoit les deux textes et décide.
- Les connexions, mots de passe, codes, données de carte et contrôles anti-robot vous reviennent. Dans une image envoyée au modèle, les champs secrets et les cadres de paiement, de connexion et de contrôle anti-robot sont masqués.
- Les fenêtres privées, vos autres onglets dans une fenêtre où Mibo travaille, les cadres d’un site réglé sur **Ne jamais autoriser**, les pages du navigateur lui-même, celles des extensions et les fichiers locaux ne sont ni lus ni utilisés.

Sous macOS et Linux, une page s’ouvre dans votre navigateur et Mibo n’y agit pas.

## Autres programmes (Windows)

- Le modèle de vérification automatique détermine le type de chaque programme d’après son fichier. Les terminaux, les réglages du système et de sécurité et les gestionnaires de mots de passe ne sont jamais utilisés. Une fenêtre qui contient un champ de mot de passe exige votre accord avant l’envoi d’une capture.
- Avec la protection standard, les programmes financiers, les programmes d’installation et les autres agents sont utilisés. Un clic qui envoie quelque chose dans un programme financier est soumis chaque fois comme un paiement, une tâche saisie dans un autre agent chaque fois comme l’octroi d’un accès, et le début d’une installation comme l’octroi d’un accès, une fois par programme d’installation et par tâche. Un programme dont le type reste indéterminé exige un accord une fois.
- La protection stricte n’utilise aucun d’eux et demande votre accord avant d’envoyer la capture d’une fenêtre susceptible de montrer des e-mails ou de l’argent.

## Aide à l’écran (Windows)

Ce que Mibo trace sur une fenêtre n’y change rien et n’exige donc aucun accord. Vous effectuez chaque étape ou choisissez **Faire à ma place** ; ce que Mibo fait alors suit les règles ci-dessus. À côté d’un bouton payant figure la phrase de l’application, pas celle du modèle, et rien n’est tracé sur un champ de mot de passe.

## Commandes et fichiers

- Les modifications dans vos dossiers (Bureau, Documents, Téléchargements, Images, Musique, Vidéos) et dans ceux que vous autorisez sont faites directement. Celles qui touchent d’autres lieux et les suppressions vers la corbeille passent d’abord par la vérification automatique.
- Les fichiers de Mibo, les clés de connexion et les données des navigateurs, gestionnaires de mots de passe, portefeuilles et messageries ne sont jamais ouverts. Modifier des fichiers système, des emplacements de démarrage ou les fichiers de réglages et de règles d’autres agents exige chaque fois votre accord.
- Les fichiers qu’une commande supprime définitivement sont d’abord copiés afin de pouvoir annuler. Supprimer ainsi un lecteur, votre dossier utilisateur ou un dossier autorisé en entier, ou plus que ce qui peut être copié, exige votre accord comme suppression définitive.
- Avant qu’un programme s’exécute avec les droits de votre compte, les dossiers qui lui sont confiés sont copiés de la même manière. S’ils sont trop volumineux, l’étape indique qu’ils ne pourront pas être restaurés.
- Le code impossible à analyser à l’avance, comme celui qui exécute ce qu’il télécharge ou décode, et les fichiers téléchargés depuis internet exigent chaque fois votre accord avec la protection standard et sont bloqués avec la protection stricte.
- **Windows :** les commandes s’exécutent dans le bac à sable des commandes. Une commande jugée en lecture seule ne peut rien changer, une commande qui a besoin du réseau peut se connecter avec des clés SSH et cloud, et une installation garde l’accès au réseau mais ne peut pas lire les dossiers de clés. Aucune commande ne peut ouvrir un dossier réglé sur **Ne jamais autoriser**, sauf si ce dossier est la racine d’un lecteur, contient votre dossier utilisateur ou celui de Mibo, ou se trouve sur un autre ordinateur ; là, l’analyse des commandes le garde fermé.
- **Windows 11 avec les mises à jour de novembre 2026 ou ultérieures :** une boucle, un script ou un programme en ligne de commande s’exécute en outre sans accès au réseau et ne peut modifier que son propre dossier, copié au préalable. Une commande qui ne peut pas fonctionner ainsi s’exécute dans le bac à sable après l’accord de la vérification automatique. C’est le cas de celles qui ont besoin du réseau, de la corbeille, de Git Bash, de hooks Git, d’une application du Microsoft Store ou d’une fenêtre, et de celles qui travaillent dans un dossier trop volumineux ou sur un partage réseau.
- **macOS et Linux :** une commande simple qui ne fait que lire s’exécute aussitôt. Toute autre passe par la vérification automatique et, si le système le permet, s’exécute sans réseau et ne peut modifier que son propre dossier. Une commande qui a besoin du réseau s’exécute de la même façon, ne se connecte que par le filtre réseau et ne peut ouvrir ni les dossiers de clés, ni les données des autres programmes, ni les dossiers réglés sur **Ne jamais autoriser**. Un push, une installation et une commande qui a besoin d’autres dossiers s’exécutent avec les droits de votre compte.
- **Filtre réseau :** une commande ainsi contenue et, sous Windows, une commande qui a besoin du réseau ou une installation se connectent par le filtre réseau de Mibo. Il refuse un site réglé sur **Ne jamais autoriser** ou **Demander à chaque fois**, car personne ne peut être sollicité pendant l’exécution d’une commande, ainsi qu’une adresse de cet ordinateur ou de votre propre réseau, sauf si une règle autorise cette adresse précise. Avec la vérification automatique, celle-ci juge tout autre site d’après son nom avant que la commande s’y connecte ; sinon, la commande se connecte. Le système astreint la commande au filtre sous macOS, sous Linux 6.7 ou ultérieur et sous Windows avec le bac à sable des commandes sur **Renforcé** ; ailleurs, seuls les programmes qui suivent les paramètres de proxy passent par lui. Sous Windows, les connexions de Git à un autre ordinateur, comme un pull ou un push, n’y passent pas.
- La protection stricte ferme en outre les données de tous les autres programmes, demande votre accord avant qu’une commande utilise un dossier situé ailleurs sur le lecteur Windows et bloque une commande transmise par `cmd /c` ou `powershell -Command`.

## Documents et graphiques

Pour créer une présentation, un document, un classeur ou un graphique, Mibo écrit un script exécuté par le Python intégré à l’application. Sous Windows 11 avec les mises à jour de novembre 2026 ou ultérieures, sous macOS et sous un Linux récent, ce script ne peut modifier que le dossier de la discussion et n’a pas accès au réseau ; rien n’est donc demandé. Ailleurs, il est d’abord lu et vérifié, comme toute commande.

## Connecteurs

- Les appels aux outils d’un connecteur passent par la vérification automatique comme toute autre action. Un outil qui se dit en lecture seule ne bénéficie pas d’une vérification allégée. Si l’auteur d’un outil le signale comme destructif, la vérification automatique en est informée ; avec la protection stricte, un tel outil demande un accord chaque fois.
- Un programme connecteur local que vous ajoutez démarre avec Mibo. Si sa commande change, un nouvel accord est nécessaire. Sous Windows, il s’exécute dans le bac à sable, garde l’accès au réseau et ne peut pas lire les fichiers de connexion comme `.ssh` ou `.aws`. Ses programmes qui suivent les paramètres de proxy passent par le filtre réseau, qui refuse un site réglé sur **Ne jamais autoriser**.

## Tâches planifiées

- En l’absence de l’utilisateur, seules s’exécutent les tâches que vous créez et la lecture de sources publiques pour les recommandations.
- Un rappel ou une tâche qui ne fait que lire est créé aussitôt et peut être annulé. Avec la protection stricte, une tâche qui solliciterait très souvent le modèle fait d’abord l’objet d’une question.
- Une tâche qui agit est créée aussitôt lorsque votre propre message indique le site, le destinataire et le texte exact, que rien d’autre n’a été lu et qu’elle s’exécute au plus 24 fois par jour. Toute autre ne s’active que depuis sa question, qui montre ce qu’elle pourra faire. Sans cela, la tâche ne fait que lire et proposer.
- Avec la protection stricte, une telle tâche n’agit que dans votre navigateur. Avec la protection standard, elle dispose des outils de son domaine, et la vérification automatique compare chaque action à la tâche.
- Une action qui exige votre accord vous attend. Avec la protection standard, elle n’est pas effectuée mais figure sous le message de l’exécution.
- Une tâche peut d’abord être exécutée une fois sous vos yeux. Les exécutions suivantes font alors ce que celle-ci a fait et rien d’autre, aux deux niveaux.

## Vos propres règles

Vous pouvez définir des règles pour un dossier, un programme, un site ou un connecteur, ou les énoncer dans la discussion : **Toujours autoriser**, **Demander à chaque fois** ou **Ne jamais autoriser**. En cas de chevauchement, la plus stricte s’applique. Aucune règle ne couvre ce qui exige toujours votre accord. Un dossier réglé sur **Ne jamais autoriser** est aussi fermé par le système lui-même : sous Windows à toutes les commandes, et sous macOS et Linux à toutes les commandes que le système isole. Un site réglé sur **Ne jamais autoriser** est aussi fermé aux commandes par le filtre réseau.
