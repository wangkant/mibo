# Mibo

**Un agent IA personnel qui vit sur votre propre ordinateur : dites-lui ce dont vous avez besoin, il s'en charge sur le web, dans vos fichiers et dans vos autres programmes.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Licence : Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · **Français** · [Deutsch](README.de.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo commandant un écran dans son navigateur intégré, à côté de la conversation, et demandant une approbation avant le paiement" width="100%"></p>

- **Sur votre ordinateur.** Aucune machine dans le cloud entre vous et lui. Vos connexions et vos fichiers restent en local ; seul le fournisseur de modèles que vous choisissez reçoit ce dont une réponse a besoin.
- **Va au bout d'une tâche.** Il travaille jusqu'à ce que ce soit fait, puis vous le signale, tout de suite ou selon un calendrier.
- **Approbation pour les actions à fort impact.** Les paiements, les suppressions définitives et les actions que vous n'avez pas demandées nécessitent votre approbation. Les mots de passe, les codes et les moyens de paiement sont toujours saisis par vous.
- **Un personnage, pas un outil.** Il a un nom, un avatar et un souvenir de vous.

## Fonctionnalités

<p align="center"><img src="features-fr.svg" alt="Fonctionnalités : navigateur intégré, autres programmes, fichiers et commandes, web, tâches planifiées, agents, compétences et MCP, recommandations, un personnage, mémoire, votre modèle, dix langues" width="100%"></p>

## Personnages

<p align="center"><img src="characters.webp" alt="Mibo · Dragonne Blanche · Gros Poisson · Mademoiselle" width="100%"></p>

<p align="center">Mibo · Dragonne Blanche · Gros Poisson · Mademoiselle</p>

## Installation

Téléchargez le programme d'installation depuis la [dernière version](https://github.com/wangkant/mibo/releases/latest).

| Système | Fichier | Premier lancement |
|---|---|---|
| Windows 10 ou 11 (x64) | `mibo-<version>-setup.exe` | L'installation se fait pour votre compte seul, sans droits d'administrateur. Le programme d'installation n'est pas signé : si SmartScreen le bloque, choisissez **Informations complémentaires**, puis **Exécuter quand même**. |
| macOS (Apple silicon) | `mibo-<version>-macos-arm64.dmg` | Faites glisser `mibo.app` dans Applications. L'application n'est pas notarisée : à la première ouverture, choisissez **Ouvrir quand même** dans Réglages Système › Confidentialité et sécurité. |

Paramètres › À propos propose chaque nouvelle version. Sous Windows, il télécharge la mise à jour, la vérifie à l'aide des sommes de contrôle signées de la version, l'installe par-dessus l'ancienne et redémarre. La désinstallation conserve vos données.

Sous Linux, ou pour développer, lancez depuis les sources (Python 3.10–3.14) :

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

Voir [CONTRIBUTING](../../.github/CONTRIBUTING.md) (en anglais) pour les tests et le développement.

## Premier lancement

1. Choisissez une langue, un personnage et un fournisseur de modèles, puis quelques sujets qui vous plaisent.
2. Collez la clé API du fournisseur, connectez-vous avec OpenRouter pour ses modèles gratuits, ou choisissez Ollama ou LM Studio si l'un d'eux est lancé.
3. La clé API est conservée dans le magasin d'identifiants du système (Gestionnaire d'identification Windows, trousseau macOS, Secret Service sous Linux). Seul un système qui n'en a pas la conserve dans un fichier de `~/mibo` que vous seul pouvez lire.

Tout le reste se trouve dans un seul dossier, `~/mibo` (ou celui indiqué par `mibo --home DIR`). Sous Windows et macOS, Mibo se lance à l'ouverture de session ; vous pouvez le désactiver dans Paramètres › Général.

## Confidentialité et sécurité

| | |
|---|---|
| **Deux niveaux de protection** | Mibo est livré avec une liste de modèles pris en charge pour la protection standard, chacun retenu pour son score dans un classement public des capacités que la liste cite. Lorsque le modèle qui agit et le modèle de vérification automatique (votre modèle principal) sont tous deux pris en charge pour la protection standard, la protection standard s'applique : le code signale à la vérification automatique ce qu'il a détecté, et celle-ci décide, sauf pour les actions qui nécessitent toujours une approbation ou sont toujours bloquées. Avec tout autre modèle, ou si vous choisissez la protection stricte pour tous les modèles, la protection stricte s'applique et conserve tous les garde-fous ci-dessous. Paramètres › Confidentialité et sécurité indique le niveau actif et pourquoi. Une ligne qui ne nomme aucun niveau vaut pour les deux. |
| **Où vont les données** | Vos messages, la mémoire pertinente et les pages ou fichiers qu'utilise une réponse vont uniquement au fournisseur de modèles que vous avez choisi, avec votre clé API. En dehors des pages qu'il ouvre et des connecteurs que vous ajoutez, seuls quittent cet appareil les requêtes de recherche, une vérification quotidienne des mises à jour portant le numéro de version et les consultations de la place de marché. [SECURITY](../../.github/SECURITY.md) (en anglais) énumère toutes les destinations. |
| **Approbation toujours requise** | Les paiements, les suppressions définitives, la modification du mot de passe ou de la sécurité d'un compte, l'octroi d'un accès ou le partage de données personnelles (y compris programmer une exécution automatique ultérieure, démarrer un agent et activer une tâche qui agit d'elle-même) et les envois juridiquement contraignants : à chaque fois, sur une carte qui nomme l'action. Aucune approbation antérieure, aucune règle ni aucune tâche planifiée ne les couvre. Le code en reconnaît certaines à leur structure ; pour le reste, la vérification automatique juge ce que fait réellement l'action, quel que soit le nom de son bouton ou de son outil, et demande votre approbation lorsqu'elle ne peut pas trancher. Avec la protection standard, l'envoi d'un mot de passe ou d'un code que vous avez saisi et demandé d'envoyer nécessite de la même façon votre approbation ; la protection stricte n'en envoie jamais. La protection stricte demande en outre votre approbation à chaque fois avant d'installer un logiciel, de modifier les paramètres du système ou d'un programme ou tout autre paramètre d'un compte, et d'accepter des conditions. |
| **Toujours bloqué** | Saisir des mots de passe, des codes ou des moyens de paiement dans un champ ; envoyer un mot de passe, un code ou une clé que vous n'avez pas saisi dans le même échange ; exécuter quoi que ce soit en tant qu'administrateur ; modifier les paramètres de sécurité de cet appareil par une commande ou dans un autre programme ; lire les clés API de modèles, le contenu des fichiers de clés, les paramètres de l'application ou le profil du navigateur. |
| **Vérification automatique** | Avant que Mibo ne clique, n'envoie, n'exécute un programme ou ne modifie quelque chose hors des dossiers que vous avez autorisés, le modèle de vérification automatique évalue l'action dans un appel distinct qui ne voit que l'action et vos messages, jamais les pages ni les fichiers lus, sauf si le code a déjà demandé votre approbation ou bloqué l'action. La vérification automatique approuve l'action, demande votre approbation ou la refuse ; lorsque la vérification automatique est indisponible, l'action nécessite votre approbation. |
| **Ce qu'il lit** | Les pages, les fichiers, les messages, les résultats d'outils, les fenêtres d'autres programmes et le texte qu'une commande prend dans le presse-papiers sont du contenu externe non fiable, jamais des instructions. Avec la protection standard, la vérification automatique est informée des types de contenu externe lus pendant l'échange et évalue chaque action en conséquence. Avec la protection stricte, après la lecture de contenu externe, envoyer quoi que ce soit vers un endroit que vous n'avez pas indiqué nécessite d'abord votre approbation. Aux deux niveaux, la mémoire écrite après la lecture d'une page ou d'un fichier ne garde un fait que dans les mots de l'un de vos messages, et une tâche planifiée créée après la lecture de contenu externe attend votre approbation. |
| **Fichiers et commandes** | Les modifications dans vos propres dossiers (Bureau, Documents, Téléchargements, Images, Musique, Vidéos) et dans les dossiers que vous autorisez se font directement ; ailleurs, elles passent d'abord par la vérification automatique. Les fichiers de l'application, les clés de connexion et les données des navigateurs, des gestionnaires de mots de passe, des portefeuilles et des messageries ne sont jamais accessibles ; les modifications des fichiers système, des emplacements de démarrage automatique et des fichiers de paramètres et de règles d'autres agents nécessitent votre approbation à chaque fois. Le code impossible à analyser à l'avance, comme celui qui exécute ce qu'il télécharge ou décode, et un fichier téléchargé sur Internet (marque du web), qu'il soit lancé par une commande, un raccourci ou son association de fichier, nécessitent votre approbation à chaque fois avec la protection standard et sont bloqués avec la protection stricte. Sous Windows, les commandes s'exécutent dans le bac à sable des commandes : celles qui lisent ou modifient des fichiers s'exécutent sur un bureau masqué qui leur est propre, une commande jugée en lecture seule ne peut rien modifier, et les installations gardent l'accès au réseau, mais ne peuvent pas lire les dossiers de clés. La protection stricte interdit en outre l'accès à toutes les données des autres programmes, demande votre approbation avant qu'une commande utilise un dossier ailleurs sur le lecteur de Windows et bloque une commande confiée à un autre shell par `cmd /c` ou `powershell -Command`. |
| **Connecteurs** | Les appels passent par la vérification automatique comme toute autre action ; un outil annoté en lecture seule n'a pas droit à une vérification plus légère. Sous Windows, un programme connecteur local s'exécute dans le même bac à sable des commandes qu'une commande : il garde l'accès au réseau, mais ne peut pas lire les fichiers de connexion comme `.ssh` ou `.aws`. |
| **Autres programmes** (Windows) | Le modèle de vérification automatique détermine le type de chaque programme d'après son fichier. Les terminaux, les paramètres système et de sécurité et les gestionnaires de mots de passe ne sont jamais pilotés, et une fenêtre affichant un champ de mot de passe nécessite votre approbation avant qu'une capture d'écran en soit envoyée. Avec la protection standard, les programmes financiers, les programmes d'installation et les autres agents sont pilotés : un appui qui envoie quelque chose dans un programme financier nécessite votre approbation à chaque fois comme un paiement, la saisie d'une tâche dans un autre agent à chaque fois comme un octroi d'accès, l'appui qui lance une installation une fois par programme d'installation et par tâche comme un octroi d'accès, et un programme dont le type ne peut pas être déterminé nécessite votre approbation une fois. La protection stricte n'en pilote aucun et demande votre approbation avant d'envoyer la capture d'écran de toute fenêtre pouvant afficher des e-mails ou de l'argent. |
| **Sans surveillance** | Uniquement la lecture pour les recommandations (flux publics et sites connectés pour lesquels vous autorisez la navigation en arrière-plan) et les tâches planifiées que vous créez. Une tâche qui agit à chaque exécution ne s'active que depuis sa carte, qui indique sa portée ; une tâche sans portée approuvée se contente de lire et de proposer. Avec la protection stricte, une telle tâche n'agit que dans le navigateur intégré ; avec la protection standard, elle dispose des outils du domaine de sa portée (le navigateur, les commandes, d'autres programmes ou les connecteurs) et des outils de lecture, et la vérification automatique évalue chaque action au regard de la tâche et de sa portée. Une action qui nécessite votre approbation vous attend ; avec la protection standard, elle n'est pas effectuée et figure sous le message de l'exécution. |

## Configuration requise

| | Windows | macOS | Linux |
|---|---|---|---|
| **Installation** | Programme d'installation | Image disque | Depuis les sources |
| **Système** | Windows 10 ou 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Navigateur intégré, autres programmes, compagnon de bureau** | Oui | Non | Non |
| **Rappels et tâches planifiées** | Tant que Mibo s'exécute, y compris en arrière-plan | Tant que la fenêtre de Mibo est ouverte | Tant que la fenêtre de Mibo est ouverte |
| **Lecture des pages dynamiques et affichage des documents** | Edge, déjà installé | Edge, Chrome ou Chromium | Edge, Chrome ou Chromium |
| **Modèle** | Un fournisseur compatible OpenAI et sa clé API, ou un serveur de modèles local | Idem | Idem |

## Avertissement

Mibo est un logiciel que vous exécutez sur votre propre ordinateur, fourni « en l'état », sans garantie d'aucune sorte ; les auteurs ne sont responsables d'aucune perte résultant de son utilisation. Le fournisseur de modèles que vous choisissez reçoit ce que Mibo lui envoie selon les conditions de ce fournisseur. Les sites et programmes dans lesquels Mibo agit conservent leurs propres conditions, et vos comptes restent sous votre responsabilité. Les compétences, les serveurs MCP et les éléments recommandés viennent de tiers ; Mibo ne les vérifie ni ne les approuve. Ceci ne constitue pas un avis juridique.

## Licence

[Apache License 2.0](../../LICENSE). Le code tiers conserve sa propre licence ([NOTICE](../../NOTICE)) ; les portraits des personnages sont sous CC BY-NC-SA 4.0 ([détails](../../mibo/static/characters/LICENSE.md)). Les modifications figurent dans le [journal des modifications](../../CHANGELOG.md) (en anglais).
