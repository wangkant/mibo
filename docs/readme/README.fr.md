<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a> · <b>Français</b> · <a href="README.de.md">Deutsch</a> · <a href="README.pt-BR.md">Português</a> · <a href="README.ru.md">Русский</a></sub></p>

<p align="center"><img src="../../mibo/static/app.png" alt="" width="80" height="80"></p>

<h1 align="center">Mibo</h1>

<p align="center"><b>Un agent IA personnel et open source pour votre ordinateur</b></p>

<p align="center">Mibo crée des documents, organise des fichiers, fait des recherches sur le web et exécute des tâches planifiées.<br>Sous Windows, il travaille aussi dans votre navigateur et vos autres programmes, et vous montre à l’écran où cliquer.</p>

<p align="center"><a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="windows-dark.svg"><img src="windows.svg" alt="Télécharger pour Windows" height="46"></picture></a>&nbsp;&nbsp;<a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="mac-dark.svg"><img src="mac.svg" alt="Télécharger pour macOS" height="46"></picture></a></p>

<p align="center"><sub>Windows 10 et 11 · macOS sur puce Apple · <a href="#exécuter-depuis-le-code-source">Linux depuis le code source</a> · Gratuit · Apache License 2.0</sub></p>

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="La fenêtre de Mibo, en anglais. À gauche, la demande d’une présentation à partir des ventes du quatrième trimestre rangées dans Documents, et la réponse avec le fichier terminé. À droite, les diapositives : une couverture, les résultats en chiffres et un graphique par mois." width="100%"></picture><br><sub>Mibo sous Windows, en anglais, avec un contenu d’exemple</sub></p>

## Fonctionnalités

**Documents**<br>
Crée des présentations, des documents Word, des classeurs et des graphiques à la mise en page originale, tous modifiables dans Office. Complète vos présentations et modèles existants. Ni Office ni Python ne sont nécessaires.

**Fichiers**<br>
Recherche, organise et modifie les fichiers de votre ordinateur. Chaque réponse énumère ses modifications, qui peuvent être annulées.

**Navigateur et programmes de bureau (Windows)**<br>
Remplit des formulaires, compare des pages et accomplit d’autres tâches dans votre propre navigateur, où vous êtes déjà connecté, ainsi que dans les programmes installés. Une petite barre en haut de l’écran indique l’étape en cours et permet d’arrêter à tout moment. Testé avec Edge, Chrome et Firefox.

**Aide à l’écran (Windows)**<br>
Montre où cliquer et quoi saisir, par des traits, des flèches et de courtes notes tracés sur la fenêtre que vous utilisez. Vous effectuez chaque étape et pouvez confier la suite à Mibo.

<p align="center"><img src="works-en.webp" alt="Mibo remplit dans le navigateur le formulaire d’une bibliothèque pour réserver une salle de réunion. La barre en haut indique l’étape en cours et comporte un bouton d’arrêt." width="410"> <img src="shows-en.webp" alt="Mibo montre comment prolonger des prêts : un cercle autour du bouton « Renew all », accompagné d’une courte note. La barre en haut permet de confier la suite à Mibo." width="410"></p>

**Recherche sur le web**<br>
Effectue des recherches, lit des pages et des documents, et répond avec des liens vers les sources. Aucun compte de recherche n’est nécessaire.

**Tâches planifiées**<br>
Exécute des tâches aux heures définies, surveille les changements de pages web, de prix et de dossiers, et transmet les résultats dans la discussion ou sur votre téléphone.

<p align="center"><img src="files-en.webp" alt="Un dossier de téléchargements trié par type : onze fichiers déplacés, énumérés un à un, avec la possibilité d’annuler" width="410"> <img src="schedule-en.webp" alt="Un résumé quotidien de l’actualité : la tâche planifiée et son premier résultat le lendemain matin, avec des liens vers les sources" width="410"></p>

**Accès rapide**<br>
S’ouvre au-dessus de n’importe quel programme avec Ctrl+Alt+Espace sous Windows ou ⌃⇧Espace sur Mac.

**Mémoire**<br>
Conserve des faits et des projets issus de vos discussions pour les tâches suivantes. Vous pouvez les modifier ou les supprimer à tout moment.

**Compétences et connecteurs**<br>
Ajoute des capacités au moyen de compétences `SKILL.md`, et l’accès aux e-mails, aux agendas, aux notes et à d’autres services au moyen de connecteurs MCP.

**Agents et personnages**<br>
Permet de créer plusieurs agents, chacun avec ses instructions et ses discussions. D’autres personnages s’ajoutent sous forme de packs ou se créent avec le [kit de création de personnages](../../docs/character-kit/README.md) (en anglais).

## Confidentialité et sécurité

- **Stockage local :** Les discussions, la mémoire et les connexions sont enregistrées sur votre ordinateur. Aucun compte Mibo n’est nécessaire.
- **Envoi de données :** Le contenu nécessaire à une réponse est envoyé au fournisseur de modèles que vous choisissez. Avec un modèle local, il reste sur votre ordinateur. [Données et réseau](../../.github/SECURITY.md) (en anglais)
- **Vérification des actions :** Les actions qui ne font que lire ou qui sont réversibles s’exécutent directement. Les autres passent d’abord par une vérification distincte, qui reçoit votre demande et l’action, mais pas le texte intégral des pages et des fichiers lus.
- **Confirmation :** Les paiements, les suppressions définitives, les changements de sécurité d’un compte, l’octroi d’un accès, la communication de données personnelles et les envois juridiquement contraignants exigent chaque fois votre confirmation.
- **Identifiants :** Mibo ne saisit ni mots de passe, ni codes de vérification, ni données de paiement. Ces étapes vous reviennent.
- **Annulation :** Les modifications de fichiers peuvent être annulées pendant 30 jours au maximum. Les fichiers impossibles à restaurer sont énumérés.

Les vérifications sont effectuées par le modèle que vous choisissez et peuvent comporter des erreurs. Dans votre navigateur, Mibo peut utiliser tous les comptes auxquels vous êtes connecté et ne voit pas ce qu’une page envoie en arrière-plan. Contrôlez le résultat des tâches importantes. [Autorisations et règles de vérification](RULES.fr.md)

## Modèles et coûts

Mibo est gratuit. L’utilisation des modèles est soumise aux conditions et aux tarifs du fournisseur que vous choisissez.

| Connexion | Coût et conditions |
|---|---|
| **Clé API** | Facturée par le fournisseur ; une limite mensuelle peut être définie dans Mibo. L’application présente 16 fournisseurs par ordre de nom et accepte toute autre adresse compatible OpenAI. Gemini, Groq, OpenRouter et Zhipu GLM comprennent un quota gratuit. |
| **Connexion à un compte** OpenAI ou OpenRouter | OpenAI : nécessite ChatGPT Go, Plus, Pro ou Business ; l’utilisation est décomptée des limites de l’abonnement. OpenRouter : modèles gratuits, avec 50 requêtes par jour. Une tâche peut utiliser plusieurs requêtes, et certains fournisseurs conservent les données reçues. |
| **Modèle local** dans LM Studio ou Ollama | Gratuit. Nécessite une longueur de contexte d’au moins 32 000. |

Toutes les fonctionnalités, sauf la discussion et la recherche web, nécessitent un modèle prenant en charge l’appel d’outils.

## Installation

1. Téléchargez la [dernière version](https://github.com/wangkant/mibo/releases/latest) et ouvrez-la.
   - **Windows**<br>
     Le programme d’installation ne comporte pas de signature de code : si SmartScreen le bloque, choisissez **Informations complémentaires**, puis **Exécuter quand même**.
   - **macOS**<br>
     Faites glisser `mibo.app` dans Applications. L’application n’est pas notarisée : à la première ouverture, choisissez **Ouvrir quand même** dans Réglages Système › Confidentialité et sécurité.
2. Connectez un modèle sur le premier écran.
3. Saisissez une tâche, par exemple `Trie mon dossier Téléchargements par type`.

Les versions sont [compilées à partir de ce dépôt par GitHub Actions](https://github.com/wangkant/mibo/actions/workflows/release.yml). L’application signale les nouvelles versions. Vos données se trouvent dans le dossier `mibo` de votre dossier utilisateur et sont conservées à la désinstallation, sauf si vous choisissez de les supprimer.

### Configuration requise

| Plateforme | Configuration | Navigateur, programmes de bureau et aide à l’écran |
|---|---|---|
| **Windows** | Windows 10 ou 11, x64. Aucun droit d’administrateur requis. | Pris en charge |
| **macOS** | Puce Apple | Non pris en charge |
| **Linux** | Python 3.10–3.14, [depuis le code source](#exécuter-depuis-le-code-source) | Non pris en charge |

Les tâches planifiées s’exécutent lorsque Mibo est ouvert. Une tâche manquée est exécutée une fois dès que Mibo est de nouveau disponible.

### Exécuter depuis le code source

<details>
<summary>Instructions pour Linux et macOS</summary>

<br>

Sous Debian et Ubuntu, installez d’abord les paquets système nécessaires :

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Installez ensuite Mibo et démarrez-le :

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

</details>

## Documentation

[Journal des modifications](../../CHANGELOG.md) (en anglais) · [Autorisations et règles de vérification](RULES.fr.md) · [Politique de sécurité et flux de données](../../.github/SECURITY.md) (en anglais)

## Contribuer

Signalez les problèmes et proposez des fonctionnalités dans les [Issues](https://github.com/wangkant/mibo/issues). L’environnement de développement et les tests sont décrits dans le [guide de contribution](../../.github/CONTRIBUTING.md) (en anglais). Signalez les failles de sécurité en privé, comme l’indique la [politique de sécurité](../../.github/SECURITY.md) (en anglais).

## Licence

Copyright Qiankang (Kant) Wang. Mibo est distribué sous licence [Apache License 2.0](../../LICENSE). Les composants tiers conservent [leurs propres licences](../../NOTICE), et les illustrations des packs de personnages sont sous licence [CC BY-NC-SA 4.0](../../data/characters/README.md). Mibo est fourni « en l’état », sans garantie d’aucune sorte. C’est un projet indépendant, sans lien avec les entreprises citées sur cette page.

<a href="https://github.com/wangkant/mibo/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a> <a href="https://github.com/wangkant/mibo/releases/latest"><img src="https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release" alt="Release"></a>
