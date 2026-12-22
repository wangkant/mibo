# Mibo

**Un agent IA personnel qui travaille sur votre propre ordinateur. Dites-lui ce dont vous avez besoin et il s'en charge : dans vos fichiers, sur le web et, sous Windows, dans vos autres programmes. Les paiements et les suppressions définitives attendent toujours votre approbation.**

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="La fenêtre de Mibo, avec l'interface en anglais : une discussion à côté de la page de commande d'une boutique, ouverte dans le navigateur intégré. Mibo a préparé la commande d'un écran ; dans la discussion, une carte indique « Cette action effectue un paiement et ne peut pas être annulée » et propose « Payer $279.00 » et « Annuler »." width="100%"></picture><br><sub>Mibo sous Windows, en attente d'une approbation avant un paiement. La boutique est un exemple.</sub></p>

<p align="center"><b><a href="https://github.com/wangkant/mibo/releases/latest">Télécharger pour Windows</a></b> · <b><a href="https://github.com/wangkant/mibo/releases/latest">Télécharger pour macOS</a></b> · <a href="#exécuter-depuis-le-code-source">Exécuter depuis le code source sous Linux</a></p>

<p align="center">Gratuit et open source. Aucun compte Mibo à créer. Vous choisissez le modèle d'IA : un modèle gratuit, un modèle pour lequel vous avez une clé API ou un modèle qui s'exécute sur votre ordinateur.</p>

<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a> · <b>Français</b> · <a href="README.de.md">Deutsch</a> · <a href="README.pt-BR.md">Português (Brasil)</a> · <a href="README.ru.md">Русский</a></sub></p>

## Ce que vous pouvez lui demander

- **« Commande sur shop.example l'écran 4K de 27 pouces avec USB-C le moins cher »**<br>
  Mibo parcourt les pages de la boutique dans son navigateur intégré, à côté de la discussion, en utilisant le compte avec lequel vous vous y êtes connecté. Le paiement attend votre approbation. Si le site exige une vérification humaine, Mibo vous laisse la main sur la page. *Windows*
- **« Range mon dossier Téléchargements par type de fichier »**<br>
  Les fichiers sont répartis dans des dossiers, la réponse énumère chaque modification et un seul clic suffit à les annuler. *Windows, macOS, Linux*
- **« Chaque matin à 8 h, résume-moi les dernières actualités »**<br>
  La tâche est créée et affiche sa prochaine exécution. Le résumé arrive dans la discussion, avec des liens. *Windows, macOS, Linux, [tant que Mibo est lancé](#configuration-requise)*
- **« Trouve les principales actualités technologiques du jour, avec des liens vers les sources »**<br>
  Mibo effectue une recherche sur le web et répond avec des liens. Aucun compte auprès d'un service de recherche n'est nécessaire. *Windows, macOS, Linux*

Les trois premières demandes nécessitent un modèle prenant en charge l'appel d'outils. Mibo le vérifie dès qu'un modèle est connecté et affiche le résultat dans Paramètres › Modèle.

<p align="center"><img src="files-en.webp" alt="Interface en anglais, après « Range mon dossier Téléchargements par type de fichier » : onze fichiers déplacés dans Documents, Images et Musique, énumérés un par un, avec le bouton « Annuler ces modifications »" width="410" align="top"> <img src="schedule-en.webp" alt="Interface en anglais, après « Chaque matin à 8 h, résume-moi les dernières actualités » : la tâche créée, avec sa prochaine exécution et « Annuler », puis le premier résumé, le lendemain matin, avec des liens vers ses sources" width="410" align="top"></p>

## Vous gardez le contrôle

- **Il demande votre approbation avant toute action irréversible**<br>
  Les paiements, les suppressions définitives, la modification du mot de passe ou de la sécurité d'un compte, l'octroi d'un accès ou le partage de données personnelles, ainsi que les envois qui vous engagent juridiquement, nécessitent votre approbation à chaque fois. Aucune approbation antérieure ne les couvre.
- **Vous saisissez vous-même les informations secrètes**<br>
  Mibo ne saisit jamais de mots de passe, de codes ni de données de paiement. Il vous laisse la main sur la page pour que vous le fassiez.
- **Les actions sont vérifiées avant d'être exécutées**<br>
  Les actions qui ne font que lire ou qui peuvent être annulées s'exécutent directement. Toute autre action est d'abord évaluée par votre modèle principal, dans un appel distinct qui ne voit jamais les pages ni les fichiers lus. Lorsque cette vérification est indisponible, l'action nécessite votre approbation.
- **Aucun serveur Mibo intermédiaire**<br>
  Les discussions, les fichiers et les connexions à vos comptes sont conservés sur votre ordinateur. Le fournisseur de modèles que vous choisissez reçoit ce dont une réponse a besoin ; avec un modèle qui s'exécute sur votre ordinateur, ces données n'en sortent pas non plus.
- **Les modifications de fichiers peuvent être annulées**<br>
  Pendant 30 jours au maximum, un seul clic annule ce qu'une réponse a modifié dans vos fichiers. Les fichiers modifiés de nouveau entre-temps restent tels quels, et certains, comme un fichier de plus de 20 Mo dont le contenu a été modifié, ne peuvent pas être restaurés ; Mibo en indique alors le nombre.

[Toutes les règles en détail](#confidentialité-et-sécurité)

## Installation

- **Windows 10 ou 11 (x64)** : `mibo-<version>-setup.exe`, dans la [dernière version](https://github.com/wangkant/mibo/releases/latest)<br>
  L'installation se fait pour votre compte, sans droits d'administrateur. Le programme d'installation ne comporte pas de signature de code : si SmartScreen le bloque, choisissez **Informations complémentaires**, puis **Exécuter quand même**.
- **macOS (puce Apple)** : `mibo-<version>-macos-arm64.dmg`, dans la [dernière version](https://github.com/wangkant/mibo/releases/latest)<br>
  Faites glisser `mibo.app` dans Applications. L'application n'est pas notarisée : à la première ouverture, choisissez **Ouvrir quand même** dans Réglages Système › Confidentialité et sécurité.

Connectez ensuite un modèle, puis écrivez ce dont vous avez besoin. Il y a trois façons d'en connecter un :

- **Vous connecter avec OpenRouter** et utiliser ses modèles gratuits : 50 requêtes par jour tant que vous n'avez pas acheté 10 crédits. Une tâche peut consommer plusieurs requêtes, et certains fournisseurs gratuits conservent les données qu'ils reçoivent.
- **Coller une clé API** d'un fournisseur de la liste ou de tout autre fournisseur compatible OpenAI. OpenRouter, Google Gemini, Groq et Zhipu proposent une offre gratuite.
- **Utiliser Ollama ou LM Studio** si l'un d'eux est lancé sur votre ordinateur. Ni compte ni clé API ne sont nécessaires.

Les clés API sont conservées dans le magasin d'identifiants du système (Gestionnaire d'identification Windows, trousseau macOS, Secret Service sous Linux). Elles ne sont enregistrées dans un fichier, lisible par vous seul, que si le système ne possède pas de tel magasin. Tout le reste se trouve dans un seul dossier, `~/mibo` (ou celui indiqué par `mibo --home DIR`), que la désinstallation conserve.

Sous Windows et macOS, Mibo se lance à l'ouverture de session ; vous pouvez désactiver cette option dans Paramètres › Général. Chaque nouvelle version est proposée dans Paramètres › À propos. Sous Windows, Mibo télécharge la mise à jour, la vérifie à l'aide des sommes de contrôle signées de la publication, l'installe par-dessus l'ancienne version et redémarre ; sous macOS, il ouvre l'image disque vérifiée et vous laisse procéder à l'installation.

### Exécuter depuis le code source

Sous Linux ou macOS, avec Python 3.10 à 3.14 :

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

Sous Debian et Ubuntu, installez d'abord ce dont la fenêtre a besoin :

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Lancé depuis un dépôt cloné, Mibo conserve ses données dans ce dossier, sauf si vous indiquez `--home DIR`. Pour les tests et le développement, voir [CONTRIBUTING](../../.github/CONTRIBUTING.md) (en anglais).

## Toutes les fonctionnalités

| | | Systèmes |
|---|---|---|
| **Navigateur intégré** | Des onglets à côté de la discussion. Mibo clique, saisit du texte et envoie des fichiers sur les pages sous vos yeux ; vous pouvez prendre le contrôle à tout moment. | Windows |
| **Autres programmes** | Pilote les fenêtres des autres programmes au moyen d'UI Automation. | Windows |
| **Fichiers** | Recherche, lit, écrit et déplace des fichiers dans vos dossiers. | Tous |
| **Commandes** | Exécute des commandes PowerShell dans un bac à sable. | Windows |
| **Web** | Lit des pages et effectue des recherches sur le web, sans clé API de recherche. | Tous |
| **Tâches planifiées** | Des rappels, des tâches et des vérifications qui s'exécutent selon une planification et rendent compte dans la discussion. | Tous |
| **Agents** | Vos propres agents, avec des instructions permanentes et leurs propres discussions. | Tous |
| **Compétences et MCP** | Des compétences `SKILL.md` et des serveurs MCP issus de places de marché au contenu sélectionné. Une compétence qui exécute un script ou une commande ne fonctionne que sous Windows. | Tous |
| **Recommandations** | Une à la fois, quand vous le demandez, avec la raison de ce choix. | Tous |
| **Mémoire** | Des faits et des projets datés qui vous concernent, modifiés ou supprimés à votre demande. | Tous |
| **Votre modèle** | Tout fournisseur compatible OpenAI, ou bien Ollama et LM Studio. | Tous |
| **Dix langues** | L'ensemble de l'interface. | Tous |

Un modèle sans appel d'outils peut discuter et répondre à partir de recherches web. Les fichiers, les commandes, l'utilisation du navigateur, l'utilisation de l'ordinateur et les tâches planifiées nécessitent l'appel d'outils.

## Personnages

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="characters-still.webp"><img src="characters.webp" alt="Mibo, Dragonne Blanche, Gros Poisson et Mademoiselle" width="100%"></picture></p>

<p align="center">Mibo · Dragonne Blanche · Gros Poisson · Mademoiselle</p>

Votre agent a un nom, un visage et une façon de parler. Choisissez l'un des quatre personnages ou créez le vôtre. Sous Windows, il peut aussi se tenir sur le bureau : Paramètres › Général › Afficher le compagnon de bureau.

## Confidentialité et sécurité

Vos messages, les éléments utiles de la mémoire et les pages ou fichiers qu'utilise une réponse ne sont transmis qu'au fournisseur de modèles que vous avez choisi, avec votre clé API. En dehors des pages que Mibo ouvre et des connecteurs que vous ajoutez, seuls quittent cet appareil les requêtes de recherche, une vérification quotidienne des mises à jour, qui transmet le numéro de version, et les consultations de la place de marché. [SECURITY](../../.github/SECURITY.md) (en anglais) énumère toutes les destinations.

<details>
<summary><b>Toutes les règles en détail</b></summary>

| | |
|---|---|
| **Deux niveaux de protection** | Mibo est fourni avec une liste de modèles pris en charge pour la protection standard, chacun y figurant d'après son score dans un classement public des capacités des modèles, que la liste cite. Lorsque le modèle qui agit et le modèle de vérification automatique (votre modèle principal) sont tous deux pris en charge pour la protection standard, c'est elle qui s'applique : le code signale ce qu'il détecte à la vérification automatique, qui prend la décision, sauf pour les actions qui nécessitent toujours une approbation ou sont toujours bloquées. Avec tout autre modèle, ou si vous choisissez la protection stricte pour tous les modèles, la protection stricte s'applique et conserve tous les garde-fous ci-dessous. Paramètres › Confidentialité et sécurité indique le niveau appliqué et la raison. Une ligne qui ne mentionne aucun niveau vaut pour les deux. |
| **Approbation toujours requise** | Les paiements, les suppressions définitives, la modification du mot de passe ou de la sécurité d'un compte, l'octroi d'un accès ou le partage de données personnelles (y compris programmer sur cet ordinateur une exécution automatique ultérieure, démarrer un agent et activer une tâche qui agit d'elle-même) et les envois qui vous engagent juridiquement : à chaque fois, sur une carte qui nomme l'action. Aucune approbation antérieure, aucune règle ni aucune tâche planifiée ne les couvre. Le code en reconnaît certains à leur structure ; pour le reste, la vérification automatique juge ce que fait réellement l'action, quel que soit le nom de son bouton ou de son outil, et exige votre approbation lorsqu'elle ne peut pas trancher. Avec la protection standard, l'envoi d'un mot de passe ou d'un code que vous avez saisi et demandé d'envoyer nécessite votre approbation de la même façon ; la protection stricte n'en envoie jamais. La protection stricte exige également votre approbation à chaque fois avant d'installer un logiciel, avant de modifier les paramètres du système ou d'un programme ou tout autre paramètre d'un compte, et avant d'accepter des conditions. |
| **Toujours bloqué** | Saisir des mots de passe, des codes ou des données de paiement dans un champ ; envoyer un mot de passe, un code ou une clé que vous n'avez pas saisis pendant ce tour de discussion ; exécuter quoi que ce soit en tant qu'administrateur ; modifier les paramètres de sécurité de cet appareil par une commande ou dans un autre programme ; lire les clés API des modèles, le contenu des fichiers de clés, les paramètres de l'application ou le profil du navigateur. |
| **Vérification automatique** | Les actions qui ne font que lire ou qui peuvent être annulées s'exécutent directement. Avant que Mibo n'envoie quelque chose, n'exécute un programme ou ne modifie quoi que ce soit hors des dossiers que vous avez autorisés, le modèle de vérification automatique évalue l'action dans un appel distinct qui ne voit que l'action et vos messages, jamais les pages ni les fichiers lus, sauf si le code a déjà exigé votre approbation ou bloqué l'action. La vérification automatique approuve l'action, la refuse ou exige votre approbation ; lorsqu'elle est indisponible, l'action nécessite votre approbation. |
| **Ce qu'il lit** | Les pages, les fichiers, les messages, les résultats d'outils, les fenêtres des autres programmes et le texte qu'une commande prend dans le presse-papiers sont du contenu externe non fiable, jamais des instructions. Avec la protection standard, la vérification automatique est informée des types de contenu externe lus pendant le tour et en tient compte pour évaluer chaque action. Avec la protection stricte, après la lecture de contenu externe, tout envoi vers une destination que vous n'avez pas nommée nécessite d'abord votre approbation. Aux deux niveaux, la mémoire écrite après la lecture d'une page ou d'un fichier ne conserve un fait que dans les termes de l'un de vos messages, et une tâche planifiée créée après la lecture de contenu externe attend votre approbation. |
| **Fichiers et commandes** | Les modifications dans vos propres dossiers (Bureau, Documents, Téléchargements, Images, Musique, Vidéos) et dans les dossiers que vous autorisez se font directement ; les modifications partout ailleurs, ainsi que toute suppression vers la Corbeille, passent d'abord par la vérification automatique. Mibo n'accède jamais aux fichiers de l'application, aux clés de connexion ni aux données des navigateurs, des gestionnaires de mots de passe, des portefeuilles et des messageries ; la modification des fichiers système, des emplacements de démarrage automatique et des fichiers de paramètres et de règles d'autres agents nécessite votre approbation à chaque fois. Le code qui ne peut pas être analysé à l'avance, comme celui qui exécute ce qu'il télécharge ou décode, et les fichiers téléchargés depuis Internet (Mark of the Web), qu'ils soient lancés par une commande, un raccourci ou leur association de fichier, nécessitent votre approbation à chaque fois avec la protection standard et sont bloqués avec la protection stricte. Les commandes ne s'exécutent que sous Windows, dans le bac à sable des commandes : celles qui lisent ou modifient des fichiers s'exécutent sur un bureau masqué qui leur est propre, une commande évaluée comme étant en lecture seule ne peut rien modifier, et les installations gardent l'accès au réseau, mais ne peuvent pas lire les dossiers de clés. La protection stricte rend en outre inaccessibles toutes les données des autres programmes, exige votre approbation avant qu'une commande n'utilise un dossier situé ailleurs sur le lecteur de Windows et bloque toute commande confiée à un autre shell par `cmd /c` ou `powershell -Command`. |
| **Connecteurs** | Les appels passent par la vérification automatique comme toute autre action ; un outil annoté en lecture seule ne bénéficie pas d'une vérification allégée. Sous Windows, le programme d'un connecteur local s'exécute dans le même bac à sable qu'une commande : il garde l'accès au réseau, mais ne peut pas lire les fichiers de connexion comme `.ssh` ou `.aws`. |
| **Autres programmes** (Windows) | Le modèle de vérification automatique détermine le type de chaque programme d'après son fichier. Les terminaux, les paramètres système et de sécurité et les gestionnaires de mots de passe ne sont jamais pilotés, et l'envoi d'une capture d'écran d'une fenêtre qui affiche un champ de mot de passe nécessite votre approbation. Avec la protection standard, les programmes financiers, les programmes d'installation et les autres agents peuvent être pilotés : tout clic qui envoie quelque chose dans un programme financier nécessite votre approbation à chaque fois, au même titre qu'un paiement ; la saisie d'une tâche dans un autre agent, à chaque fois également, au même titre que l'octroi d'un accès ; le clic qui lance une installation, une fois par programme d'installation dans chaque tâche, au même titre que l'octroi d'un accès ; et un programme dont le type ne peut pas être déterminé, une fois. Avec la protection stricte, aucun de ces programmes n'est piloté, et votre approbation est requise avant l'envoi d'une capture d'écran de toute fenêtre susceptible d'afficher des e-mails ou des données financières. |
| **Sans surveillance** | Uniquement la lecture pour les recommandations (les flux publics et les sites où vous êtes connecté et dont vous autorisez la consultation en arrière-plan) et les tâches planifiées que vous créez. Un rappel ou une tâche en lecture seule que vous demandez est créé immédiatement et peut être annulé ; avec la protection stricte, si l'exécution doit être très fréquente, Mibo vous pose d'abord la question. Une tâche qui agit à chaque exécution ne s'active que depuis sa carte, qui indique son périmètre ; sans périmètre approuvé, elle se contente de lire et de proposer. Avec la protection stricte, une telle tâche n'agit que dans le navigateur intégré ; avec la protection standard, elle dispose des outils du domaine de son périmètre (le navigateur, les commandes, les autres programmes ou les connecteurs) et des outils de lecture, et la vérification automatique évalue chaque action au regard de la tâche et de son périmètre. Une action qui nécessite votre approbation reste en attente ; avec la protection standard, elle est indiquée sous le message de l'exécution au lieu d'être effectuée. |

</details>

## Configuration requise

| | Windows | macOS | Linux |
|---|---|---|---|
| **Installation** | Programme d'installation | Image disque | Depuis le code source |
| **Système** | Windows 10 ou 11, x64 | Puce Apple | Python 3.10 à 3.14 |
| **Navigateur intégré, commandes, autres programmes, compagnon de bureau** | Oui | Non | Non |
| **Rappels et tâches planifiées** | Tant que Mibo est lancé, y compris en arrière-plan | Tant que la fenêtre de Mibo est ouverte | Tant que la fenêtre de Mibo est ouverte |
| **Lecture des pages dynamiques et affichage des documents** | Edge (préinstallé) | Edge, Chrome ou Chromium | Edge, Chrome ou Chromium |
| **Modèle** | Une connexion à OpenRouter, la clé API d'un fournisseur compatible OpenAI ou un serveur de modèles local | Idem | Idem |

## Avertissement

Mibo est un logiciel que vous exécutez sur votre propre ordinateur, fourni « en l'état », sans garantie d'aucune sorte ; les auteurs ne sauraient être tenus responsables d'une quelconque perte résultant de son utilisation. Le fournisseur de modèles que vous choisissez reçoit ce que Mibo lui envoie, et les conditions de ce fournisseur s'y appliquent. Les sites et les programmes dans lesquels Mibo agit conservent leurs propres conditions, et vos comptes restent sous votre responsabilité. Les compétences, les serveurs MCP et les éléments recommandés proviennent de tiers ; Mibo ne les vérifie ni ne les cautionne. Le présent texte ne constitue pas un avis juridique.

## Licence

[Apache License 2.0](../../LICENSE). Le code tiers conserve sa propre licence ([NOTICE](../../NOTICE)) ; les portraits des personnages sont sous licence CC BY-NC-SA 4.0 ([détails](../../mibo/static/characters/LICENSE.md)). Les modifications sont répertoriées dans le [journal des modifications](../../CHANGELOG.md) (en anglais).

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Licence : Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)
