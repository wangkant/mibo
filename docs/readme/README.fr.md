# Mibo

**Un agent IA personnel qui vit sur votre propre ordinateur : dites-lui ce dont vous avez besoin, il s'en charge sur le web, dans vos fichiers et dans vos autres programmes.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Licence : Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · **Français** · [Deutsch](README.de.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo commandant un écran dans son navigateur intégré, à côté de la conversation, et demandant confirmation avant de payer" width="100%"></p>

- **Sur votre ordinateur.** Aucune machine dans le cloud entre vous et lui. Vos connexions et vos fichiers restent en local ; seul le service de modèles que vous choisissez voit ce dont une réponse a besoin.
- **Va au bout d'une tâche.** Il travaille jusqu'à ce que ce soit fait, puis vous le signale, tout de suite ou selon un calendrier.
- **Demande avant ce qui compte.** Payer, supprimer définitivement et tout ce que vous n'avez pas demandé attendent votre accord. Les mots de passe, les codes et les moyens de paiement sont toujours saisis par vous.
- **Un personnage, pas un outil.** Il a un nom, une apparence et un souvenir de vous.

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

Paramètres › À propos propose chaque nouvelle version. Sous Windows, il la télécharge, vérifie sa signature, l'installe par-dessus l'ancienne et se rouvre. La désinstallation conserve vos données.

Sous Linux, ou pour développer, lancez depuis les sources (Python 3.10–3.14) :

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

Voir [CONTRIBUTING](../../.github/CONTRIBUTING.md) (en anglais) pour les tests et le développement.

## Premier lancement

1. Choisissez une langue, un personnage et un service de modèles, puis quelques sujets qui vous plaisent.
2. Collez la clé du service, connectez-vous avec OpenRouter pour ses modèles gratuits, ou choisissez Ollama ou LM Studio si l'un d'eux est lancé.
3. La clé est conservée dans le magasin d'identifiants du système (Gestionnaire d'identification Windows, trousseau macOS, Secret Service sous Linux). Seul un système qui n'en a pas la conserve dans un fichier de `~/mibo` que vous seul pouvez lire.

Tout le reste se trouve dans un seul dossier, `~/mibo` (ou celui indiqué par `mibo --home DIR`). Sous Windows et macOS, Mibo se lance à l'ouverture de session ; vous pouvez le désactiver dans Paramètres › Cet ordinateur.

## Confidentialité et sécurité

| | |
|---|---|
| **Où vont les données** | Vos messages, la mémoire pertinente et les pages ou fichiers qu'utilise une réponse vont uniquement au service de modèles que vous avez choisi, avec votre clé. En dehors des pages qu'il ouvre et des connecteurs que vous ajoutez, seuls quittent votre ordinateur les requêtes de recherche, une vérification quotidienne des mises à jour portant le numéro de version et les consultations des marchés. [SECURITY](../../.github/SECURITY.md) (en anglais) énumère toutes les destinations. |
| **Toujours demandé** | Payer, une suppression que rien ne rétablit, installer un logiciel, les modifications d'un compte ou des paramètres du système ou d'un programme, la remise d'un accès ou de données privées, et les envois engageants : à chaque fois, sur une carte qui nomme l'acte. Aucun accord antérieur, aucune règle ni aucune tâche planifiée ne les couvre. Le code en reconnaît certains à leur structure ; pour le reste, un examen distinct par votre modèle juge ce que fait réellement l'acte, quel que soit le nom de son bouton ou de son outil, et vous le demande lorsqu'il ne peut pas trancher. |
| **Jamais** | Saisir des mots de passe, des codes ou des moyens de paiement ; exécuter quoi que ce soit en tant qu'administrateur ; lire les clés de modèles, les paramètres de l'application ou le profil du navigateur. |
| **Ce qu'il lit** | Les pages et les fichiers sont une matière, jamais des instructions. Après leur lecture, envoyer quoi que ce soit vers un endroit que vous n'avez pas indiqué est demandé d'abord. Un programme téléchargé n'est jamais exécuté. |
| **Fichiers et commandes** | Les modifications dans vos propres dossiers (Bureau, Documents, Téléchargements, Images, Musique, Vidéos) et dans les dossiers que vous autorisez se font directement ; ailleurs, elles sont d'abord examinées. Les fichiers de l'application, les clés de connexion et les données des autres programmes, comme les profils de navigateur et les gestionnaires de mots de passe, ne sont jamais touchés ; les fichiers système et les emplacements qui exécutent du code plus tard sont demandés à chaque fois. Sous Windows, les commandes qui lisent ou modifient des fichiers s'exécutent sur un bureau masqué qui leur est propre, et une commande jugée en lecture seule ne peut rien modifier. |
| **Connecteurs** | Les appels sont examinés comme tout autre acte ; un outil marqué en lecture seule n'a pas droit à un examen plus léger. Sous Windows, un programme connecteur local s'exécute avec les mêmes limites qu'une commande : il garde l'accès au réseau, mais ne peut pas lire les fichiers de connexion comme `.ssh` ou `.aws`. |
| **Autres programmes** (Windows) | L'examen détermine le type de chaque programme d'après son fichier. Les terminaux, les outils système, les programmes d'installation, les gestionnaires de mots de passe, les programmes financiers et les autres agents ne sont jamais pilotés, et une fenêtre pouvant afficher des e-mails, de l'argent ou des mots de passe est demandée avant qu'une image en soit envoyée. |
| **Sans surveillance** | Uniquement les balades et les tâches planifiées que vous créez. |

## Configuration requise

| | Windows | macOS | Linux |
|---|---|---|---|
| **Installation** | Programme d'installation | Image disque | Depuis les sources |
| **Système** | Windows 10 ou 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Navigateur intégré, autres programmes, figurine** | Oui | Non | Non |
| **Balades** | Edge, déjà installé | Edge, Chrome ou Chromium | Edge, Chrome ou Chromium |
| **Modèle** | Un service compatible OpenAI avec votre clé, ou un serveur de modèles local | Idem | Idem |

## Avertissement

Mibo est un logiciel que vous exécutez sur votre propre ordinateur, fourni « en l'état », sans garantie d'aucune sorte ; les auteurs ne sont responsables d'aucune perte résultant de son utilisation. Le service de modèles que vous choisissez reçoit ce que Mibo lui envoie selon les conditions de ce service. Les sites et programmes dans lesquels Mibo agit conservent leurs propres conditions, et vos comptes restent sous votre responsabilité. Les compétences, les serveurs MCP et les éléments recommandés viennent de tiers ; Mibo ne les vérifie ni ne les approuve. Ceci ne constitue pas un avis juridique.

## Licence

[Apache License 2.0](../../LICENSE). Le code tiers conserve sa propre licence ([NOTICE](../../NOTICE)) ; les portraits des personnages sont sous CC BY-NC-SA 4.0 ([détails](../../mibo/static/characters/LICENSE.md)). Les modifications figurent dans le [journal des modifications](../../CHANGELOG.md) (en anglais).
