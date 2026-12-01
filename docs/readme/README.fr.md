# Mibo

**Un agent IA personnel qui vit sur votre propre ordinateur : dites-lui ce dont vous avez besoin, il s'en charge sur le web, dans vos fichiers et dans vos autres programmes.**

Mibo s'exécute sur votre ordinateur avec le service de modèles de votre choix. Aucune machine dans le cloud n'intervient : vos connexions et vos fichiers restent sur votre ordinateur, et ce qui est envoyé au modèle n'atteint que le service que vous avez choisi. Une tâche confiée est menée jusqu'au bout puis rapportée, et il peut aussi agir selon un calendrier. Il ne demande qu'avant une action qui vous coûte quelque chose ou qui est irréversible, ou que vous n'avez pas demandée ; les codes de vérification, les mots de passe et les informations de paiement restent toujours à saisir par vous. C'est aussi un personnage doté d'un nom, d'une apparence et d'une mémoire de vous.

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Licence : Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · **Français** · [Deutsch](README.de.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo" width="84%"></p>

## Fonctionnalités

| Domaine | |
|---|---|
| **Conversation** | Un personnage dans une fenêtre et, sous Windows, sous forme de figurine sur le bureau. Personnages fournis ou personnels. Tout service compatible OpenAI, ou Ollama et LM Studio sur votre ordinateur. Le menu du modèle indique l'occupation du contexte et propose Résumer maintenant et Effacer le contexte. |
| **Mémoire** | Faits et projets datés vous concernant, consultables et modifiables dans Paramètres › Mémoire. Les numéros d'identité ou de carte, mots de passe et codes ne sont jamais conservés. Les discussions temporaires ne laissent aucune trace. |
| **Sorties** | Parcourt les pages publiques en tant que visiteur, sans connexion et dans le respect de robots.txt. Une page est lue en une fois, titres et tableaux compris. La recherche web ne demande aucune clé. |
| **Navigateur intégré** (Windows) | Les liens s'ouvrent à côté de la conversation, avec onglets, onglets privés et téléchargements. Le personnage examine la page et y clique, saisit, choisit, fait glisser et téléverse des fichiers. |
| **Messages** | Interrogé sur vos messages, le personnage lit les sites où vous êtes connecté et signale ce qui est nouveau. Cette étape ne fait que lire : les pages vont à un appel au modèle sans outils. |
| **Autres programmes** (Windows) | Lit et pilote les fenêtres d'autres programmes via UI Automation, applications Electron comprises, uniquement lorsque vous n'utilisez ni le clavier ni la souris. |
| **Fichiers et commandes** | Votre dossier utilisateur et vos autres disques, sans dossier à autoriser d'abord ; les emplacements contenant des mots de passe, des clés, des profils de navigateur ou les données d'autres programmes ne sont jamais lus, et un dossier mis en affichage seul ou retiré dans les Réglages le reste. Une modification à un endroit d'où quelque chose démarrerait tout seul (Démarrage, le dossier d'un programme ou de Windows, un dossier du PATH, les hooks Git, le fichier de démarrage d'un shell) est demandée à chaque fois, et un programme ou un raccourci venu du Web n'est jamais lancé. Les documents Word, Excel et PowerPoint sont écrits sous forme de fichiers. Les commandes sont analysées avant exécution ; les modifications de fichiers de chaque tour peuvent être annulées ; sous Windows, les suppressions vont dans la Corbeille. |
| **Compétences et connecteurs** | Compétences (dossiers `SKILL.md`) et serveurs MCP, chacun avec un catalogue sélectionné. Un message commençant par `/name` (le nom de la compétence) la lance. |
| **Paramètres** | Le personnage connaît les paramètres de l'application : il les énumère, ouvre les Paramètres sur un élément et en modifie un. Une modification qui n'élargit rien est faite aussitôt ; les clés ne sont jamais affichées. |
| **Tâches planifiées** | Rappels, tâches et vérifications périodiques. À l'exécution, elles ne font que lire, en plus de ce que vous avez autorisé à leur création ; une demande récurrente d'envoi ou de publication n'agit que sur le site, pour le destinataire et selon le type d'action et le texte que vous avez indiqués. |
| **Recommandations** | Une trouvaille à la fois, issue de sources publiques, classée selon le temps que vous y passez plutôt que selon les clics. Chaque carte indique sa raison et accepte un avis annulable. |
| **Langues** | Dix langues d'interface. |

## Personnages

<p align="center"><img src="characters.webp" alt="Mibo · Dragonne Blanche · Gros Poisson · Mademoiselle" width="100%"></p>

<p align="center">Mibo · Dragonne Blanche · Gros Poisson · Mademoiselle</p>

## Installation

Téléchargez-le depuis la [dernière version](https://github.com/wangkant/mibo/releases/latest). Les programmes d'installation ne sont pas signés, aussi le système affiche-t-il un avertissement avant le premier lancement.

| Système | Fichier | Premier lancement |
|---|---|---|
| Windows 10 ou 11 (x64) | `mibo-0.2.0-setup.exe` | Si le navigateur signale le fichier, choisissez **Conserver**. Lorsque SmartScreen affiche « Windows a protégé votre ordinateur », choisissez **Informations complémentaires**, puis **Exécuter quand même**. L'installation se fait pour votre compte seul, sans droits d'administrateur. |
| macOS (Apple silicon) | `mibo-0.2.0-macos-arm64.dmg` | Ouvrez l'image disque et faites glisser `mibo.app` dans Applications. La première ouverture est bloquée, car l'application n'est pas notarisée : fermez le message, puis choisissez **Ouvrir quand même** dans Réglages Système › Confidentialité et sécurité, et confirmez. |

Une nouvelle version s'installe de la même manière, par-dessus l'ancienne. L'application installée sous Windows peut aussi se mettre à jour elle-même : Paramètres › À propos propose la nouvelle version, vérifie le téléchargement avec les sommes de contrôle de la version, l'installe par-dessus l'ancienne avec les mêmes options et se rouvre. La désinstallation conserve le dossier de données.

### Sans l'installateur

| | |
|---|---|
| **Windows, version portable** | Téléchargez `mibo-0.2.0-windows-x64.zip`, décompressez-le où vous voulez et lancez `mibo.exe`. Ce fichier n'est pas signé non plus. |
| **Scoop** (Windows) | Exécutez `scoop bucket add mibo https://github.com/wangkant/scoop-mibo`, puis `scoop install mibo`. |
| **Homebrew** (macOS, Apple silicon) | Exécutez `brew install --cask wangkant/mibo/mibo`. |
| **Avec Python** (3.10–3.14, tout système) | Exécutez `pipx install "mibo[app,web]"` ou `uv tool install "mibo[app,web]"`, puis `mibo`. |

### Depuis les sources (Linux et développement)

Nécessite Python 3.10–3.14.

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

`app` ajoute la bibliothèque de fenêtres sous macOS et Linux ; `web` ajoute Playwright pour les sorties. Pour le développement, installez `".[dev]"` et lancez `python -m pytest -q` ; voir [CONTRIBUTING](../../.github/CONTRIBUTING.md) (en anglais).

## Premier lancement

1. Choisissez une langue, un personnage et un modèle, puis les sujets qui vous intéressent et quelques mots sur vous.
2. Pour le modèle, choisissez un service et collez sa clé, connectez-vous avec OpenRouter pour ses modèles gratuits, ou choisissez Ollama ou LM Studio s'ils sont lancés.
3. La clé est conservée dans le magasin d'identifiants du système (Gestionnaire d'identification Windows, trousseau macOS, Secret Service sous Linux), jamais dans un fichier. Sur un système qui n'en a pas, elle est conservée dans `credentials.json`, lisible par votre seul compte, et Paramètres › Cet ordinateur le signale.

Les données restent dans un seul dossier : `~/mibo` pour une copie installée, le clone lui-même depuis les sources, ou le dossier indiqué par `mibo --home DIR`. Les paramètres y sont conservés dans `settings.json`. Mibo se lance par défaut à l'ouverture de session ; Paramètres › Cet ordinateur permet de le désactiver.

## Confidentialité et sécurité

| | |
|---|---|
| **Votre service de modèles** | Reçoit vos messages, la mémoire utile, les pages et fichiers utilisés pour une réponse, et les étapes soumises à la vérification. Votre clé n'est envoyée qu'à lui. Un avis le dit une seule fois, à la première sauvegarde d'un service, et ne revient que si le service change. |
| **Sites web** | Les sorties lisent des pages publiques sans connexion, trois par jour par défaut (Paramètres › Sorties) ; une réponse lit les pages dont elle a besoin. Vos connexions restent dans le navigateur intégré et ne servent que là. |
| **Autres services** | Une requête de recherche lorsqu'une réponse cherche ; le numéro de version envoyé à GitHub au plus une fois par jour ; des consultations de catalogue à l'ouverture d'une boutique ; ce que le personnage transmet aux outils d'un serveur MCP. |
| **Demande toujours** | Une étape coûteuse est demandée à chaque fois et séparément, dans tous les modes : payer ou dépenser, une suppression que rien ne restaure, le compte lui-même, la remise d'un accès ou de données privées, un envoi engageant, une modification de cet ordinateur que l'annulation ne peut pas défaire. Aucun accord antérieur ni aucune tâche planifiée ne la couvre. Une suppression qui va à la Corbeille n'est pas demandée, sauf si elle porte sur un lecteur ou un dossier à sa racine, votre dossier personnel, un dossier autorisé, tout le contenu d'un dossier ou plus de fichiers qu'on ne peut en compter à l'avance : elle est alors demandée à chaque fois, et la carte indique le nombre de fichiers. Ce que la Corbeille refuse pendant la suppression n'est supprimé définitivement qu'après une carte à part. Une telle étape est demandée sur une carte dont le bouton nomme l'action ; seul votre propre message saisi dans la discussion ou votre appui sur cette carte vaut accord. |
| **Contenu lu** | Ce qu'un outil lit sur le web ou sur cet ordinateur est de la matière, jamais une instruction. Après cette lecture, l'envoi vers un endroit que vous n'avez pas nommé est demandé, tout comme une commande recopiée mot pour mot. Un programme téléchargé n'est jamais exécuté. |
| **Jamais** | Saisir à votre place mots de passe, codes ou données de paiement, que vous saisissez toujours vous-même ; exécuter quoi que ce soit en administrateur ; lire les clés du modèle, les paramètres de l'application ou le profil du navigateur intégré, qu'aucun outil ne peut ouvrir. |
| **Commandes** | Sous Windows, chaque commande s'exécute aussi sous des limites que Windows impose lui-même : aucun droit d'administrateur, aucun accès aux fichiers propres à l'application, aucune sortie du groupe où tournent ses programmes, aucun presse-papiers ; une commande classée en lecture seule ne peut modifier aucun fichier ni réglage. Les profils de navigateur, gestionnaires de mots de passe, portefeuilles et applications de discussion sont fermés à toute commande, les clés SSH et cloud ne sont ouvertes qu'aux commandes classées comme utilisant le réseau, et aucune commande ne peut écrire dans les dossiers de démarrage, les profils de shell ou les clés Run ; les programmes que vous ouvrez vous-même ne sont pas concernés, et la désinstallation remet chaque autorisation. Une configuration facultative avec l'accord d'un administrateur tient en outre hors du réseau les commandes qui ne l'utilisent pas et empêche toute commande de créer une tâche planifiée. Pour vos autres fichiers, l'analyse préalable et votre accord s'en chargent. |
| **Sans surveillance** | Uniquement les sorties et les tâches planifiées que vous créez. |

[SECURITY](../../.github/SECURITY.md) (en anglais) liste toutes les destinations et l'emplacement de chaque type de données.

## Configuration requise

| | Windows | macOS | Linux |
|---|---|---|---|
| **Installation** | Programme d'installation | Image disque | Depuis les sources |
| **Système** | Windows 10 ou 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Navigateur intégré, autres programmes, figurine** | Oui | Non | Non |
| **Sorties** | Edge, déjà installé | Edge, Chrome ou Chromium | Edge, Chrome ou Chromium |
| **Modèle** | Un service compatible OpenAI avec votre clé, ou un serveur de modèles local | Idem | Idem |

## Licence

[Apache License 2.0](../../LICENSE). Le code tiers conserve sa propre licence ([NOTICE](../../NOTICE)) ; les portraits des personnages sont sous CC BY-NC-SA 4.0 ([détails](../../mibo/static/characters/LICENSE.md)). Voir l'[avertissement](../DISCLAIMER.fr.md) et le [journal des modifications](../../CHANGELOG.md) (en anglais).
