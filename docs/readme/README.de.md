# Mibo

**Ein persönlicher KI-Agent, der auf Ihrem eigenen Computer lebt: Sagen Sie ihm, was Sie brauchen, und er erledigt es im Web, in Ihren Dateien und in Ihren anderen Programmen.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Lizenz: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · **Deutsch** · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo bestellt im integrierten Browser neben dem Chat einen Monitor und fragt vor dem Bezahlen nach" width="100%"></p>

- **Auf Ihrem Computer.** Kein Cloud-Rechner dazwischen. Ihre Anmeldungen und Dateien bleiben lokal; nur der Modelldienst Ihrer Wahl sieht, was eine Antwort braucht.
- **Führt eine Aufgabe zu Ende.** Es arbeitet, bis die Sache erledigt ist, und meldet sich dann, sofort oder nach Zeitplan.
- **Fragt vor dem, was zählt.** Bezahlen, endgültiges Löschen und alles, worum Sie nicht gebeten haben, warten auf Ihr Ja. Passwörter, Codes und Zahlungsdaten geben immer Sie selbst ein.
- **Ein Charakter, kein Werkzeug.** Es hat einen Namen, ein Aussehen und ein Gedächtnis für Sie.

## Funktionen

<p align="center"><img src="features-de.svg" alt="Funktionen: integrierter Browser, andere Programme, Dateien und Befehle, Web, geplante Aufgaben, Agenten, Skills und MCP, Empfehlungen, ein Charakter, Gedächtnis, Ihr Modell, zehn Sprachen" width="100%"></p>

## Charaktere

<p align="center"><img src="characters.webp" alt="Mibo · Weiße Drachin · Dicker Fisch · Mylady" width="100%"></p>

<p align="center">Mibo · Weiße Drachin · Dicker Fisch · Mylady</p>

## Installation

Laden Sie das Installationsprogramm aus der [neuesten Version](https://github.com/wangkant/mibo/releases/latest) herunter.

| System | Datei | Erster Start |
|---|---|---|
| Windows 10 oder 11 (x64) | `mibo-<Version>-setup.exe` | Die Installation erfolgt nur für Ihr Konto und ohne Administratorrechte. Das Installationsprogramm ist nicht codesigniert: Blockiert es SmartScreen, wählen Sie **Weitere Informationen** und dann **Trotzdem ausführen**. |
| macOS (Apple Silicon) | `mibo-<Version>-macos-arm64.dmg` | Ziehen Sie `mibo.app` in den Ordner „Programme“. Die App ist nicht notarisiert: Wählen Sie beim ersten Öffnen unter Systemeinstellungen › Datenschutz & Sicherheit **Dennoch öffnen**. |

Unter Einstellungen › Info wird jede neue Version angeboten. Unter Windows lädt Mibo sie herunter, prüft die Signatur, installiert sie über die alte und startet neu. Beim Deinstallieren bleiben Ihre Daten erhalten.

Unter Linux oder zur Entwicklung starten Sie aus dem Quellcode (Python 3.10–3.14):

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

Tests und Entwicklung: siehe [CONTRIBUTING](../../.github/CONTRIBUTING.md) (Englisch).

## Erster Start

1. Wählen Sie eine Sprache, einen Charakter und einen Modelldienst, danach ein paar Themen, die Sie mögen.
2. Fügen Sie den Schlüssel des Dienstes ein, melden Sie sich bei OpenRouter für dessen kostenlose Modelle an oder wählen Sie Ollama oder LM Studio, sofern eines davon läuft.
3. Der Schlüssel liegt im Anmeldeinformationsspeicher des Systems (Windows-Anmeldeinformationsverwaltung, macOS-Schlüsselbund, Secret Service unter Linux). Nur auf einem System ohne einen solchen Speicher liegt er in einer Datei in `~/mibo`, die nur Sie lesen können.

Alles Übrige liegt in einem einzigen Ordner, `~/mibo` (oder dem mit `mibo --home DIR` angegebenen). Unter Windows und macOS startet Mibo bei der Anmeldung; unter Einstellungen › Dieser Computer lässt sich das abschalten.

## Datenschutz und Sicherheit

| | |
|---|---|
| **Wohin Daten gehen** | Ihre Nachrichten, das passende Gedächtnis und die Seiten oder Dateien, die eine Antwort verwendet, gehen nur an den von Ihnen gewählten Modelldienst, mit Ihrem Schlüssel. Abgesehen von den Seiten, die es öffnet, und den Connectoren, die Sie hinzufügen, verlassen nur Suchanfragen, eine tägliche Update-Prüfung mit der Versionsnummer und Marktabfragen Ihren Computer. [SECURITY](../../.github/SECURITY.md) (Englisch) nennt alle Ziele. |
| **Immer gefragt** | Bezahlen, ein Löschen, das sich nicht rückgängig machen lässt, Software installieren, Änderungen an einem Konto oder an System- oder Programmeinstellungen, die Weitergabe von Zugang oder privaten Angaben und verbindliche Eingaben: jedes Mal, auf einer Karte, die die Handlung benennt. Kein früheres Ja, keine Regel und keine geplante Aufgabe deckt sie ab. Manches erkennt der Code an der Struktur; alles Übrige beurteilt eine eigene Prüfung durch Ihr Modell danach, was die Handlung wirklich bewirkt, gleich wie ihre Schaltfläche oder ihr Werkzeug heißt, und fragt Sie, wenn sie es nicht sicher sagen kann. |
| **Nie** | Passwörter, Codes oder Zahlungsdaten eingeben; irgendetwas als Administrator ausführen; Modellschlüssel, die Einstellungen der App oder das Browserprofil lesen. |
| **Was es liest** | Seiten und Dateien sind Material, nie Anweisungen. Nach dem Lesen wird vor jedem Senden an einen Ort, den Sie nicht genannt haben, gefragt. Ein heruntergeladenes Programm wird nie ausgeführt. |
| **Dateien und Befehle** | Änderungen in Ihren eigenen Ordnern (Desktop, Dokumente, Downloads, Bilder, Musik, Videos) und in Ordnern, die Sie freigeben, werden ausgeführt; Änderungen an allen anderen Orten werden zuerst geprüft. Die eigenen Dateien der App, Anmeldeschlüssel und die Daten anderer Programme, etwa Browserprofile und Passwortmanager, werden nie berührt; bei Systemdateien und Orten, die später Code ausführen, wird jedes Mal gefragt. Unter Windows laufen Befehle, die Dateien lesen oder ändern, auf einem eigenen verborgenen Desktop, und ein als schreibgeschützt eingestufter Befehl kann nichts ändern. |
| **Connectoren** | Aufrufe werden wie jede andere Handlung geprüft; ein als schreibgeschützt markiertes Werkzeug wird nicht milder geprüft. Unter Windows läuft ein lokales Connector-Programm mit denselben Grenzen wie ein Befehl: Es behält den Netzzugang, kann aber Anmeldedateien wie `.ssh` oder `.aws` nicht lesen. |
| **Andere Programme** (Windows) | Welche Art von Programm eine Datei ist, bestimmt die Prüfung. Terminals, Systemwerkzeuge, Installationsprogramme, Passwortmanager, Finanzprogramme und andere Agenten werden nie bedient, und bei Fenstern, die E-Mails, Geld oder Passwörter zeigen können, wird gefragt, bevor ein Bild davon gesendet wird. |
| **Unbeaufsichtigt** | Nur Streifzüge und die geplanten Aufgaben, die Sie anlegen. |

## Systemvoraussetzungen

| | Windows | macOS | Linux |
|---|---|---|---|
| **Installation** | Installationsprogramm | Disk-Image | Aus dem Quellcode |
| **System** | Windows 10 oder 11, x64 | Apple Silicon | Python 3.10–3.14 |
| **Integrierter Browser, andere Programme, Desktop-Figur** | Ja | Nein | Nein |
| **Streifzüge** | Edge, bereits installiert | Edge, Chrome oder Chromium | Edge, Chrome oder Chromium |
| **Modell** | Ein OpenAI-kompatibler Dienst mit Ihrem Schlüssel oder ein lokaler Modellserver | Ebenso | Ebenso |

## Haftungsausschluss

Mibo ist Software, die Sie auf Ihrem eigenen Computer ausführen, und wird „wie besehen“ ohne jede Gewährleistung bereitgestellt; die Autoren haften nicht für Verluste, die aus der Nutzung entstehen. Der von Ihnen gewählte Modelldienst erhält, was Mibo ihm sendet, nach den Bedingungen dieses Dienstes. Websites und Programme, in denen Mibo handelt, behalten ihre eigenen Bedingungen, und Ihre Konten bleiben Ihre Verantwortung. Skills, MCP-Server und empfohlene Inhalte stammen von Dritten; Mibo prüft oder empfiehlt sie nicht. Dies ist keine Rechtsberatung.

## Lizenz

[Apache License 2.0](../../LICENSE). Code Dritter behält seine eigene Lizenz ([NOTICE](../../NOTICE)); die Porträts der Figuren stehen unter CC BY-NC-SA 4.0 ([Details](../../mibo/static/characters/LICENSE.md)). Änderungen sind im [Änderungsprotokoll](../../CHANGELOG.md) (Englisch) aufgeführt.
