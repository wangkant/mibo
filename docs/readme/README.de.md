# Mibo

**Ein persönlicher KI-Agent, der auf Ihrem eigenen Computer lebt: Sagen Sie ihm, was Sie brauchen, und er erledigt es im Web, in Ihren Dateien und in Ihren anderen Programmen.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Lizenz: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · **Deutsch** · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo bestellt im integrierten Browser neben dem Chat einen Monitor und fordert vor der Zahlung eine Zustimmung an" width="100%"></p>

- **Auf Ihrem Computer.** Kein Cloud-Rechner dazwischen. Ihre Anmeldungen und Dateien bleiben lokal; nur der Modellanbieter Ihrer Wahl erhält, was eine Antwort braucht.
- **Führt eine Aufgabe zu Ende.** Es arbeitet, bis die Sache erledigt ist, und meldet sich dann, sofort oder nach Zeitplan.
- **Zustimmung bei folgenreichen Aktionen.** Zahlungen, endgültiges Löschen und Aktionen, um die Sie nicht gebeten haben, erfordern Ihre Zustimmung. Passwörter, Codes und Zahlungsdaten geben immer Sie selbst ein.
- **Ein Charakter, kein Werkzeug.** Es hat einen Namen, einen Avatar und ein Gedächtnis für Sie.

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

Unter Einstellungen › Info wird jede neue Version angeboten. Unter Windows lädt Mibo das Update herunter, überprüft es anhand der signierten Prüfsummen des Release, installiert es über die alte Version und startet neu. Beim Deinstallieren bleiben Ihre Daten erhalten.

Unter Linux oder zur Entwicklung starten Sie aus dem Quellcode (Python 3.10–3.14):

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

Tests und Entwicklung: siehe [CONTRIBUTING](../../.github/CONTRIBUTING.md) (Englisch).

## Erster Start

1. Wählen Sie eine Sprache, einen Charakter und einen Modellanbieter, danach ein paar Themen, die Sie mögen.
2. Fügen Sie den API-Schlüssel des Anbieters ein, melden Sie sich bei OpenRouter für dessen kostenlose Modelle an oder wählen Sie Ollama oder LM Studio, sofern eines davon läuft.
3. Der API-Schlüssel wird im Anmeldeinformationsspeicher des Systems gespeichert (Windows-Anmeldeinformationsverwaltung, macOS-Schlüsselbund, Secret Service unter Linux). Nur auf einem System ohne einen solchen Speicher liegt er in einer Datei in `~/mibo`, die nur Sie lesen können.

Alles Übrige liegt in einem einzigen Ordner, `~/mibo` (oder dem mit `mibo --home DIR` angegebenen). Unter Windows und macOS startet Mibo bei der Anmeldung; unter Einstellungen › Allgemein lässt sich das abschalten.

## Datenschutz und Sicherheit

| | |
|---|---|
| **Zwei Schutzebenen** | Mibo bringt eine Liste der für den Standardschutz unterstützten Modelle mit; jedes steht darauf aufgrund seiner Punktzahl in einer öffentlichen Leistungsrangliste, die die Liste als Quelle nennt. Werden das handelnde Modell und das Modell für die automatische Prüfung (Ihr Hauptmodell) beide für den Standardschutz unterstützt, gilt der Standardschutz: Der Code meldet der automatischen Prüfung, was er erkannt hat, und diese entscheidet, außer bei Aktionen, die immer Ihre Zustimmung erfordern oder immer blockiert werden. Mit jedem anderen Modell, oder wenn Sie „Strenger Schutz für alle Modelle“ wählen, gilt der strenge Schutz, der alle unten genannten Guardrails beibehält. Einstellungen › Datenschutz und Sicherheit zeigt die aktive Schutzebene und den Grund. Eine Zeile, die keine Schutzebene nennt, gilt für beide. |
| **Wohin Daten gehen** | Ihre Nachrichten, das passende Gedächtnis und die Seiten oder Dateien, die eine Antwort verwendet, gehen nur an den von Ihnen gewählten Modellanbieter, mit Ihrem API-Schlüssel. Abgesehen von den Seiten, die es öffnet, und den Connectoren, die Sie hinzufügen, verlassen nur Suchanfragen, eine tägliche Update-Prüfung mit der Versionsnummer und Marketplace-Abfragen dieses Gerät. [SECURITY](../../.github/SECURITY.md) (Englisch) nennt alle Ziele. |
| **Immer zustimmungspflichtig** | Zahlungen, endgültiges Löschen, das Ändern des Passworts oder der Sicherheit eines Kontos, das Gewähren von Zugriff oder das Teilen personenbezogener Daten (einschließlich etwas so einzurichten, dass es später von selbst läuft, einen Agenten zu starten und eine Aufgabe einzuschalten, die von selbst handelt) und rechtsverbindliche Übermittlungen: jedes Mal, auf einer Karte, die die Aktion benennt. Keine frühere Zustimmung, keine Regel und keine geplante Aufgabe deckt sie ab. Manches erkennt der Code an der Struktur; alles Übrige beurteilt die automatische Prüfung danach, was die Aktion tatsächlich bewirkt, gleich wie ihre Schaltfläche oder ihr Werkzeug heißt, und fordert Ihre Zustimmung an, wenn sie es nicht sicher sagen kann. Mit Standardschutz erfordert das Senden eines Passworts oder Codes, den Sie eingegeben und zu senden gebeten haben, ebenso Ihre Zustimmung; der strenge Schutz sendet keinen. Der strenge Schutz fordert außerdem jedes Mal Ihre Zustimmung an, bevor Software installiert, System- oder Programmeinstellungen oder andere Kontoeinstellungen geändert oder Bedingungen akzeptiert werden. |
| **Immer blockiert** | Passwörter, Codes oder Zahlungsdaten in ein Feld eingeben; ein Passwort, einen Code oder einen Schlüssel senden, den Sie im selben Gesprächsschritt nicht eingegeben haben; irgendetwas als Administrator ausführen; die Sicherheitseinstellungen dieses Geräts mit einem Befehl oder in einem anderen Programm ändern; API-Schlüssel von Modellen, den Inhalt von Schlüsseldateien, die Einstellungen der App oder das Browserprofil lesen. |
| **Automatische Prüfung** | Bevor Mibo etwas anklickt, sendet, ein Programm ausführt oder außerhalb der freigegebenen Ordner etwas ändert, bewertet das Modell für die automatische Prüfung die Aktion in einem eigenen Aufruf, der nur die Aktion und Ihre Nachrichten sieht, nie die gelesenen Seiten oder Dateien, es sei denn, der Code hat bereits Ihre Zustimmung angefordert oder die Aktion blockiert. Die automatische Prüfung genehmigt die Aktion, fordert Ihre Zustimmung an oder lehnt sie ab; ist die automatische Prüfung nicht verfügbar, erfordert die Aktion Ihre Zustimmung. |
| **Was es liest** | Seiten, Dateien, Nachrichten, Werkzeugergebnisse, Fenster anderer Programme und Text, den ein Befehl aus der Zwischenablage nimmt, sind nicht vertrauenswürdige externe Inhalte, nie Anweisungen. Mit Standardschutz wird der automatischen Prüfung mitgeteilt, welche Arten externer Inhalte im Gesprächsschritt gelesen wurden, und sie bewertet jede Aktion damit. Mit strengem Schutz erfordert nach dem Lesen externer Inhalte jedes Senden an einen Ort, den Sie nicht genannt haben, zuerst Ihre Zustimmung. Auf beiden Schutzebenen behält das Gedächtnis nach dem Lesen einer Seite oder Datei eine Tatsache nur in den Worten einer Ihrer Nachrichten, und eine geplante Aufgabe, die nach dem Lesen externer Inhalte erstellt wird, wartet auf Ihre Zustimmung. |
| **Dateien und Befehle** | Änderungen in Ihren eigenen Ordnern (Desktop, Dokumente, Downloads, Bilder, Musik, Videos) und in Ordnern, die Sie freigeben, werden ausgeführt; Änderungen an allen anderen Orten gehen zuerst an die automatische Prüfung. Auf die eigenen Dateien der App, Anmeldeschlüssel und die Daten von Browsern, Passwortmanagern, Wallets und Chat-Apps wird nie zugegriffen; Änderungen an Systemdateien, Autostartorten sowie Einstellungs- und Regeldateien anderer Agenten erfordern jedes Mal Ihre Zustimmung. Code, der nicht vorab analysiert werden kann, etwa Code, der ausführt, was er herunterlädt oder dekodiert, und eine aus dem Internet heruntergeladene Datei (Mark of the Web), ob ein Befehl, eine Verknüpfung oder die Dateizuordnung sie startet, erfordern mit Standardschutz jedes Mal Ihre Zustimmung und werden mit strengem Schutz blockiert. Unter Windows laufen Befehle in der Befehls-Sandbox: Befehle, die Dateien lesen oder ändern, laufen auf einem eigenen verborgenen Desktop, ein als schreibgeschützt eingestufter Befehl kann nichts ändern, und Installationen behalten den Netzzugang, können aber keine Schlüsselordner lesen. Der strenge Schutz verwehrt außerdem den Zugriff auf alle Daten anderer Programme, fordert Ihre Zustimmung an, bevor ein Befehl einen Ordner an anderer Stelle auf dem Windows-Laufwerk verwendet, und blockiert einen Befehl, der mit `cmd /c` oder `powershell -Command` an eine andere Shell übergeben wird. |
| **Connectoren** | Aufrufe gehen wie jede andere Aktion an die automatische Prüfung; ein als schreibgeschützt annotiertes Werkzeug wird nicht milder geprüft. Unter Windows läuft ein lokales Connector-Programm in derselben Befehls-Sandbox wie ein Befehl: Es behält den Netzzugang, kann aber Anmeldedateien wie `.ssh` oder `.aws` nicht lesen. |
| **Andere Programme** (Windows) | Welche Art von Programm eine Datei ist, bestimmt das Modell für die automatische Prüfung. Terminals, System- und Sicherheitseinstellungen und Passwortmanager werden nie bedient, und ein Fenster mit einem Passwortfeld erfordert Ihre Zustimmung, bevor ein Screenshot davon gesendet wird. Mit Standardschutz werden Finanzprogramme, Installationsprogramme und andere Agenten bedient: Ein Druck, der in einem Finanzprogramm etwas sendet, erfordert jedes Mal Ihre Zustimmung als Zahlung, das Eingeben einer Aufgabe in einen anderen Agenten jedes Mal als Gewähren von Zugriff, der Druck, der eine Installation startet, einmal je Installationsprogramm und Aufgabe als Gewähren von Zugriff, und ein Programm, dessen Art sich nicht bestimmen lässt, erfordert einmal Ihre Zustimmung. Der strenge Schutz bedient keines davon und fordert Ihre Zustimmung an, bevor ein Screenshot eines Fensters gesendet wird, das E-Mails oder Geld zeigen kann. |
| **Unbeaufsichtigt** | Nur das Lesen für Empfehlungen (öffentliche Feeds und die angemeldeten Websites, für die Sie Hintergrund-Browsing erlauben) und die geplanten Aufgaben, die Sie erstellen. Eine Aufgabe, die bei jedem Lauf handelt, wird nur über ihre Karte eingeschaltet, die ihren Umfang zeigt; eine ohne genehmigten Umfang liest nur und macht Vorschläge. Mit strengem Schutz handelt eine solche Aufgabe nur im integrierten Browser; mit Standardschutz stehen ihr die Werkzeuge des Bereichs ihres Umfangs (Browser, Befehle, andere Programme oder Connectoren) und Lesewerkzeuge zur Verfügung, und die automatische Prüfung bewertet jede Aktion anhand der Aufgabe und ihres Umfangs. Eine Aktion, die Ihre Zustimmung erfordert, wartet auf Sie; mit Standardschutz wird sie nicht ausgeführt, sondern unter der Nachricht des Laufs aufgeführt. |

## Systemvoraussetzungen

| | Windows | macOS | Linux |
|---|---|---|---|
| **Installation** | Installationsprogramm | Disk-Image | Aus dem Quellcode |
| **System** | Windows 10 oder 11, x64 | Apple Silicon | Python 3.10–3.14 |
| **Integrierter Browser, andere Programme, Desktop-Haustier** | Ja | Nein | Nein |
| **Erinnerungen und geplante Aufgaben** | Solange Mibo läuft, auch im Hintergrund | Solange das Mibo-Fenster geöffnet ist | Solange das Mibo-Fenster geöffnet ist |
| **Lesen dynamischer Seiten und Ansehen von Dokumenten** | Edge, bereits installiert | Edge, Chrome oder Chromium | Edge, Chrome oder Chromium |
| **Modell** | Ein OpenAI-kompatibler Anbieter mit Ihrem API-Schlüssel oder ein lokaler Modellserver | Ebenso | Ebenso |

## Haftungsausschluss

Mibo ist Software, die Sie auf Ihrem eigenen Computer ausführen, und wird „wie besehen“ ohne jede Gewährleistung bereitgestellt; die Autoren haften nicht für Verluste, die aus der Nutzung entstehen. Der von Ihnen gewählte Modellanbieter erhält, was Mibo ihm sendet, nach den Bedingungen dieses Anbieters. Websites und Programme, in denen Mibo handelt, behalten ihre eigenen Bedingungen, und Ihre Konten bleiben Ihre Verantwortung. Skills, MCP-Server und empfohlene Inhalte stammen von Dritten; Mibo prüft oder empfiehlt sie nicht. Dies ist keine Rechtsberatung.

## Lizenz

[Apache License 2.0](../../LICENSE). Code Dritter behält seine eigene Lizenz ([NOTICE](../../NOTICE)); die Porträts der Figuren stehen unter CC BY-NC-SA 4.0 ([Details](../../mibo/static/characters/LICENSE.md)). Änderungen sind im [Änderungsprotokoll](../../CHANGELOG.md) (Englisch) aufgeführt.
