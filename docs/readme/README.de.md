# Mibo

**Ein persönlicher KI-Agent, der auf Ihrem eigenen Computer arbeitet. Sagen Sie ihm, was Sie brauchen, und er erledigt es: in Ihren Dateien, im Web und unter Windows auch in Ihren anderen Programmen. Vor Zahlungen und endgültigem Löschen wartet er immer auf Ihre Zustimmung.**

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="Das Mibo-Fenster mit englischer Oberfläche: ein Chat, daneben im integrierten Browser die Bestellseite eines Shops. Mibo hat die Bestellung für einen Monitor ausgefüllt; auf einer Karte im Chat steht „Damit wird bezahlt; das lässt sich nicht rückgängig machen“, dazu die Schaltflächen „$279.00 bezahlen“ und „Abbrechen“." width="100%"></picture><br><sub>Mibo unter Windows wartet vor einer Zahlung auf Zustimmung. Der Shop ist ein Beispiel.</sub></p>

<p align="center"><b><a href="https://github.com/wangkant/mibo/releases/latest">Download für Windows</a></b> · <b><a href="https://github.com/wangkant/mibo/releases/latest">Download für macOS</a></b> · <a href="#aus-dem-quellcode-ausführen">Unter Linux aus dem Quellcode ausführen</a></p>

<p align="center">Kostenlos und Open Source. Kein Mibo-Konto. Das KI-Modell wählen Sie: ein kostenloses, eines, für das Sie einen API-Schlüssel haben, oder eines, das auf Ihrem Computer läuft.</p>

<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <b>Deutsch</b> · <a href="README.pt-BR.md">Português (Brasil)</a> · <a href="README.ru.md">Русский</a></sub></p>

## Was Sie Mibo auftragen können

- **„Bestelle auf shop.example den günstigsten 27-Zoll-4K-Monitor mit USB-C“**<br>
  Mibo geht die Seiten des Shops im integrierten Browser neben dem Chat durch und nutzt dabei das Konto, mit dem Sie dort angemeldet sind. Die Zahlung wartet auf Ihre Zustimmung. Verlangt die Website eine menschliche Überprüfung, übergibt Mibo Ihnen die Seite. *Windows*
- **„Sortiere meinen Downloads-Ordner nach Dateityp“**<br>
  Die Dateien werden in Ordner verschoben, die Antwort führt jede Änderung auf, und ein Klick macht sie rückgängig. *Windows, macOS, Linux*
- **„Fasse mir jeden Morgen um 8 Uhr die neuesten Nachrichten zusammen“**<br>
  Die Aufgabe wird erstellt und zeigt ihre nächste Ausführung an. Die Zusammenfassung erscheint im Chat, mit Links. *Windows, macOS, Linux, [solange Mibo läuft](#systemvoraussetzungen)*
- **„Finde die wichtigsten Technik-Nachrichten von heute und verlinke die Quellen“**<br>
  Mibo durchsucht das Web und antwortet mit Links. Ein Konto bei einem Suchdienst ist nicht nötig. *Windows, macOS, Linux*

Die ersten drei Aufgaben erfordern ein Modell, das Tool-Aufrufe unterstützt. Mibo prüft das, sobald ein Modell verbunden ist; das Ergebnis steht unter Einstellungen › Modell.

<p align="center"><img src="files-en.webp" alt="Englische Oberfläche nach dem Auftrag, den Downloads-Ordner nach Dateityp zu sortieren: elf Dateien, verschoben in die Ordner für Dokumente, Bilder und Musik und einzeln aufgeführt, darunter die Schaltfläche „Diese Änderungen rückgängig machen“" width="410" align="top"> <img src="schedule-en.webp" alt="Englische Oberfläche nach dem Auftrag, jeden Morgen um 8 Uhr die neuesten Nachrichten zusammenzufassen: die erstellte Aufgabe mit ihrer nächsten Ausführung und „Rückgängig“ sowie die erste Zusammenfassung am nächsten Morgen mit Links zu den Quellen" width="410" align="top"></p>

## Sie behalten die Kontrolle

- **Mibo fragt, bevor etwas Unwiderrufliches geschieht**<br>
  Zahlungen, endgültiges Löschen, Änderungen am Passwort oder an der Sicherheit eines Kontos, das Gewähren von Zugriff, die Weitergabe personenbezogener Daten und rechtsverbindliche Übermittlungen erfordern jedes Mal Ihre Zustimmung. Keine frühere Zustimmung deckt sie ab.
- **Vertrauliches geben Sie selbst ein**<br>
  Passwörter, Codes und Zahlungsdaten trägt Mibo nie ein, sondern überlässt Ihnen dafür die Seite.
- **Aktionen werden vorab geprüft**<br>
  Was nur liest oder sich rückgängig machen lässt, wird direkt ausgeführt. Alles andere wird zuerst in einem separaten Aufruf Ihres Hauptmodells bewertet, das die gelesenen Seiten und Dateien dabei nie zu sehen bekommt. Ist diese Prüfung nicht verfügbar, erfordert die Aktion Ihre Zustimmung.
- **Kein Mibo-Server dazwischen**<br>
  Chats, Dateien und Anmeldungen bleiben auf Ihrem Computer. Der Modellanbieter Ihrer Wahl erhält, was für eine Antwort nötig ist; läuft das Modell auf Ihrem eigenen Computer, bleibt auch das dort.
- **Dateiänderungen lassen sich rückgängig machen**<br>
  Bis zu 30 Tage lang nimmt ein Klick zurück, was eine Antwort an Ihren Dateien geändert hat. Dateien, die seitdem erneut geändert wurden, bleiben, wie sie sind. Manche lassen sich nicht wiederherstellen, etwa eine bearbeitete Datei von mehr als 20 MB; Mibo nennt dann die Anzahl.

[Alle Regeln im Einzelnen](#datenschutz-und-sicherheit)

## Installation

- **Windows 10 oder 11 (x64)**: `mibo-<Version>-setup.exe` aus der [neuesten Version](https://github.com/wangkant/mibo/releases/latest)<br>
  Die Installation gilt für Ihr Benutzerkonto und kommt ohne Administratorrechte aus. Das Installationsprogramm hat keine Codesignatur: Wenn SmartScreen es blockiert, wählen Sie **Weitere Informationen** und dann **Trotzdem ausführen**.
- **macOS (Mac mit Apple Chip)**: `mibo-<Version>-macos-arm64.dmg` aus der [neuesten Version](https://github.com/wangkant/mibo/releases/latest)<br>
  Ziehen Sie `mibo.app` in den Ordner „Programme“. Die App ist nicht notarisiert: Wählen Sie beim ersten Öffnen **Dennoch öffnen** unter Systemeinstellungen › Datenschutz & Sicherheit.

Verbinden Sie anschließend ein Modell und schreiben Sie, was Sie brauchen. Für die Verbindung gibt es drei Wege:

- **Mit OpenRouter anmelden** und dessen kostenlose Modelle verwenden: 50 Anfragen pro Tag, bis Sie 10 Credits gekauft haben. Eine Aufgabe kann mehrere Anfragen benötigen, und manche kostenlosen Anbieter speichern die Daten, die sie erhalten.
- **Einen API-Schlüssel einfügen**, den eines aufgeführten oder eines beliebigen anderen OpenAI-kompatiblen Anbieters. OpenRouter, Google Gemini, Groq und Zhipu haben ein kostenloses Kontingent.
- **Ollama oder LM Studio verwenden**, wenn eines davon auf Ihrem Computer läuft. Weder Konto noch API-Schlüssel sind nötig.

API-Schlüssel werden im Anmeldeinformationsspeicher des Systems abgelegt (Windows-Anmeldeinformationsverwaltung, macOS-Schlüsselbund, Secret Service unter Linux). Nur auf einem System ohne einen solchen Speicher liegen sie in einer Datei, die ausschließlich Sie lesen können. Alles Übrige bleibt in einem einzigen Ordner, `~/mibo` (oder `mibo --home DIR`), der beim Deinstallieren erhalten bleibt.

Unter Windows und macOS startet Mibo, wenn Sie sich am Computer anmelden; das lässt sich unter Einstellungen › Allgemein ausschalten. Unter Einstellungen › Info wird jede neue Version angeboten. Unter Windows lädt Mibo das Update herunter, überprüft es anhand der signierten Prüfsummen des Releases, installiert es über die alte Version und startet neu; unter macOS öffnet es das überprüfte Disk-Image, damit Sie die neue Version installieren.

### Aus dem Quellcode ausführen

Unter Linux oder macOS, mit Python 3.10–3.14:

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

Unter Debian und Ubuntu installieren Sie zuerst, was das Fenster benötigt:

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Aus einem Klon gestartet, speichert Mibo seine Daten im Ordner des Klons, sofern Sie nicht `--home DIR` angeben. Zu Tests und Entwicklung siehe [CONTRIBUTING](../../.github/CONTRIBUTING.md) (Englisch).

## Alle Funktionen

| | | Systeme |
|---|---|---|
| **Integrierter Browser** | Tabs neben dem Chat. Mibo klickt und tippt auf Webseiten und lädt dort Dateien hoch, während Sie zusehen; Sie können jederzeit übernehmen. | Windows |
| **Andere Programme** | Bedient die Fenster anderer Programme über UI Automation. | Windows |
| **Dateien** | Findet, liest, schreibt und verschiebt Dateien in Ihren Ordnern. | Alle |
| **Befehle** | Führt PowerShell-Befehle in einer Sandbox aus. | Windows |
| **Web** | Liest Seiten und durchsucht das Web; ein API-Schlüssel für die Suche ist nicht nötig. | Alle |
| **Geplante Aufgaben** | Erinnerungen, Aufgaben und Prüfungen, die nach Zeitplan laufen und im Chat berichten. | Alle |
| **Agenten** | Eigene Agenten mit dauerhaften Anweisungen und eigenen Chats. | Alle |
| **Skills und MCP** | `SKILL.md`-Skills und MCP-Server aus kuratierten Marketplaces. Ein Skill, der ein Skript oder einen Befehl ausführt, funktioniert nur unter Windows. | Alle |
| **Empfehlungen** | Jeweils eine, wenn Sie darum bitten, mit Begründung. | Alle |
| **Gedächtnis** | Fakten und Pläne zu Ihrer Person, mit Datum versehen; auf Wunsch geändert oder gelöscht. | Alle |
| **Ihr Modell** | Jeder OpenAI-kompatible Anbieter oder Ollama und LM Studio. | Alle |
| **Zehn Sprachen** | Die gesamte Oberfläche. | Alle |

Ein Modell ohne Tool-Aufrufe kann chatten und anhand von Websuchen antworten. Dateien, Befehle, Browsersteuerung, Computersteuerung und geplante Aufgaben erfordern Tool-Aufrufe.

## Figuren

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="characters-still.webp"><img src="characters.webp" alt="Mibo, Weiße Drachin, Dicker Fisch und Mylady" width="100%"></picture></p>

<p align="center">Mibo · Weiße Drachin · Dicker Fisch · Mylady</p>

Ihr Agent hat einen Namen, ein Gesicht und eine eigene Art zu sprechen. Wählen Sie eine der vier Figuren oder schreiben Sie eine eigene. Unter Windows kann sie auch auf dem Desktop stehen: Einstellungen › Allgemein › Desktop-Haustier anzeigen.

## Datenschutz und Sicherheit

Ihre Nachrichten, relevante Gedächtnisinhalte und die Seiten oder Dateien, die eine Antwort verwendet, gehen nur an den Modellanbieter Ihrer Wahl, mit Ihrem API-Schlüssel. Abgesehen von den Seiten, die Mibo öffnet, und den Connectoren, die Sie hinzufügen, verlassen nur Suchanfragen, eine tägliche Updateprüfung mit der Versionsnummer und Marketplace-Abfragen dieses Gerät. [SECURITY](../../.github/SECURITY.md) (Englisch) führt alle Ziele auf.

<details>
<summary><b>Alle Regeln im Einzelnen</b></summary>

| | |
|---|---|
| **Zwei Schutzebenen** | Mibo enthält eine Liste der Modelle, die für den Standardschutz unterstützt werden. Maßgeblich für die Aufnahme jedes Modells ist seine Punktzahl in einer öffentlichen Rangliste der Modellfähigkeiten, die die Liste als Quelle nennt. Werden sowohl das handelnde Modell als auch das Modell für die automatische Prüfung (Ihr Hauptmodell) für den Standardschutz unterstützt, gilt der Standardschutz: Der Programmcode meldet der automatischen Prüfung, was er erkennt, und diese trifft die Entscheidung, außer bei Aktionen, die immer eine Zustimmung erfordern oder immer blockiert werden. Bei jedem anderen Modell, oder wenn Sie „Strenger Schutz für alle Modelle“ wählen, gilt der strenge Schutz, der alle unten genannten Guardrails beibehält. Einstellungen › Datenschutz und Sicherheit zeigt die aktive Schutzebene und den Grund dafür. Eine Zeile, die keine Schutzebene nennt, gilt für beide. |
| **Erfordert immer Ihre Zustimmung** | Zahlungen, endgültiges Löschen, Änderungen am Passwort oder an der Sicherheit eines Kontos, das Gewähren von Zugriff oder die Weitergabe personenbezogener Daten (dazu zählt auch, auf diesem Computer etwas so einzurichten, dass es später von selbst läuft, einen Agenten zu starten und eine Aufgabe einzuschalten, die selbstständig handelt) und rechtsverbindliche Übermittlungen: jedes Mal, auf einer Karte, die die Aktion benennt. Keine frühere Zustimmung, keine Regel und keine geplante Aufgabe deckt sie ab. Einige erkennt der Programmcode an ihrer Struktur; bei den übrigen beurteilt die automatische Prüfung, was die Aktion tatsächlich bewirkt, unabhängig davon, wie die Schaltfläche oder das Tool heißt, und verlangt Ihre Zustimmung, wenn sie es nicht feststellen kann. Beim Standardschutz erfordert auch das Senden eines Passworts oder Codes, den Sie selbst eingegeben haben und dessen Versand Sie verlangt haben, auf dieselbe Weise Ihre Zustimmung; beim strengen Schutz wird so etwas nie gesendet. Der strenge Schutz verlangt außerdem jedes Mal Ihre Zustimmung, bevor Software installiert wird, bevor System- oder Programmeinstellungen oder sonstige Kontoeinstellungen geändert werden und bevor Nutzungsbedingungen akzeptiert werden. |
| **Immer blockiert** | Passwörter, Codes oder Zahlungsdaten in ein Feld eingeben; ein Passwort, einen Code oder einen Schlüssel senden, den Sie nicht in derselben Runde eingegeben haben; etwas als Administrator ausführen; die Sicherheitseinstellungen dieses Geräts per Befehl oder in einem anderen Programm ändern; API-Schlüssel für Modelle, den Inhalt von Schlüsseldateien, die Einstellungen der App oder das Browserprofil lesen. |
| **Automatische Prüfung** | Aktionen, die nur lesen oder sich rückgängig machen lassen, werden direkt ausgeführt. Bevor Mibo etwas sendet, ein Programm ausführt oder etwas außerhalb der von Ihnen freigegebenen Ordner ändert, bewertet das Modell für die automatische Prüfung die Aktion in einem separaten Aufruf, sofern der Programmcode nicht bereits Ihre Zustimmung verlangt oder die Aktion blockiert hat. Dabei sieht es nur die Aktion und Ihre Nachrichten, nie die gelesenen Seiten oder Dateien. Die automatische Prüfung genehmigt die Aktion, verlangt Ihre Zustimmung oder lehnt die Aktion ab; ist sie nicht verfügbar, erfordert die Aktion Ihre Zustimmung. |
| **Was Mibo liest** | Seiten, Dateien, Nachrichten, Tool-Ergebnisse, Fenster anderer Programme und Text, den ein Befehl aus der Zwischenablage übernimmt, sind nicht vertrauenswürdige externe Inhalte und nie Anweisungen. Beim Standardschutz erfährt die automatische Prüfung, welche Arten externer Inhalte in der Runde gelesen wurden, und berücksichtigt das bei jeder Aktion. Beim strengen Schutz erfordert nach dem Lesen externer Inhalte jedes Senden an ein Ziel, das Sie nicht genannt haben, zuerst Ihre Zustimmung. Auf beiden Schutzebenen gilt: Nach dem Lesen einer Seite oder Datei hält das Gedächtnis eine Tatsache nur im Wortlaut einer Ihrer Nachrichten fest, und eine geplante Aufgabe, die nach dem Lesen externer Inhalte erstellt wird, wartet auf Ihre Zustimmung. |
| **Dateien und Befehle** | Änderungen in Ihren eigenen Ordnern (Desktop, Dokumente, Downloads, Bilder, Musik, Videos) und in Ordnern, die Sie freigeben, werden direkt ausgeführt; Änderungen an allen anderen Orten und das Verschieben in den Papierkorb gehen zuerst an die automatische Prüfung. Auf die eigenen Dateien der App, auf Anmeldeschlüssel und auf die Daten von Browsern, Passwortmanagern, Wallets und Chat-Apps wird nie zugegriffen; Änderungen an Systemdateien, an Autostartorten und an den Einstellungs- und Regeldateien anderer Agenten erfordern jedes Mal Ihre Zustimmung. Code, der sich nicht vorab analysieren lässt, etwa weil er ausführt, was er herunterlädt oder decodiert, sowie eine aus dem Internet heruntergeladene Datei (Mark of the Web), unabhängig davon, ob ein Befehl, eine Verknüpfung oder ihre Dateizuordnung sie startet, erfordern beim Standardschutz jedes Mal Ihre Zustimmung und werden beim strengen Schutz blockiert. Befehle laufen nur unter Windows, und zwar in der Befehls-Sandbox: Befehle, die Dateien lesen oder ändern, laufen auf einem eigenen verborgenen Desktop; ein als nur lesend bewerteter Befehl kann nichts ändern; Installationen behalten den Netzwerkzugriff, können aber keine Schlüsselordner lesen. Beim strengen Schutz bleiben außerdem die Daten aller anderen Programme unzugänglich; er verlangt Ihre Zustimmung, bevor ein Befehl einen Ordner an anderer Stelle auf dem Windows-Laufwerk verwendet, und blockiert Befehle, die mit `cmd /c` oder `powershell -Command` an eine andere Shell übergeben werden. |
| **Connectoren** | Aufrufe gehen wie jede andere Aktion an die automatische Prüfung; ein als nur lesend gekennzeichnetes Tool wird nicht weniger streng geprüft. Unter Windows läuft ein lokales Connector-Programm in derselben Befehls-Sandbox wie ein Befehl: Es behält den Netzwerkzugriff, kann aber keine Anmeldedateien wie `.ssh` oder `.aws` lesen. |
| **Andere Programme** (Windows) | Um welche Art von Programm es sich handelt, bestimmt das Modell für die automatische Prüfung jeweils anhand der Programmdatei. Terminals, System- und Sicherheitseinstellungen sowie Passwortmanager werden nie bedient, und bei einem Fenster mit sichtbarem Passwortfeld ist Ihre Zustimmung nötig, bevor ein Screenshot davon gesendet wird. Beim Standardschutz werden Finanzprogramme, Installationsprogramme und andere Agenten bedient: Wird in einem Finanzprogramm etwas abgesendet, gilt das als Zahlung und erfordert jedes Mal Ihre Zustimmung; wird in einem anderen Agenten eine Aufgabe eingegeben, gilt das als Gewähren von Zugriff und erfordert ebenfalls jedes Mal Ihre Zustimmung; der Start einer Installation gilt gleichfalls als Gewähren von Zugriff und erfordert Ihre Zustimmung in jeder Aufgabe einmal pro Installationsprogramm; ein Programm, dessen Art sich nicht bestimmen lässt, erfordert sie einmal. Beim strengen Schutz wird keines dieser Programme bedient, und Ihre Zustimmung ist nötig, bevor ein Screenshot eines Fensters gesendet wird, das E-Mails oder Geldangelegenheiten zeigen könnte. |
| **Unbeaufsichtigt** | Ohne Ihr Beisein geschieht nur zweierlei: das Lesen für Empfehlungen (öffentliche Feeds und die Websites, bei denen Sie angemeldet sind und für die Sie das Stöbern im Hintergrund erlauben) und das Ausführen der geplanten Aufgaben, die Sie erstellen. Eine Erinnerung oder eine nur lesende Aufgabe, um die Sie bitten, wird sofort erstellt und lässt sich rückgängig machen; soll sie sehr häufig laufen, wird beim strengen Schutz zuerst nachgefragt. Eine Aufgabe, die bei jedem Lauf handelt, lässt sich nur über ihre Karte einschalten, die ihren Rahmen zeigt; ohne genehmigten Rahmen liest sie nur und macht Vorschläge. Beim strengen Schutz handelt eine solche Aufgabe nur im integrierten Browser; beim Standardschutz stehen ihr die Tools für den Bereich ihres Rahmens (Browser, Befehle, andere Programme oder Connectoren) und Tools zum Lesen zur Verfügung, und die automatische Prüfung bewertet jede Aktion anhand der Aufgabe und ihres Rahmens. Eine Aktion, die Ihre Zustimmung erfordert, wartet auf Sie; beim Standardschutz wird sie nicht ausgeführt, sondern unter der Nachricht des Laufs aufgeführt. |

</details>

## Systemvoraussetzungen

| | Windows | macOS | Linux |
|---|---|---|---|
| **Installation** | Installationsprogramm | Disk-Image | Aus dem Quellcode |
| **System** | Windows 10 oder 11, x64 | Mac mit Apple Chip | Python 3.10–3.14 |
| **Integrierter Browser, Befehle, andere Programme, Desktop-Haustier** | Ja | Nein | Nein |
| **Erinnerungen und geplante Aufgaben** | Solange Mibo läuft, auch im Hintergrund | Solange das Mibo-Fenster geöffnet ist | Solange das Mibo-Fenster geöffnet ist |
| **Lesen dynamischer Seiten und Anzeigen von Dokumenten** | Edge (vorinstalliert) | Edge, Chrome oder Chromium | Edge, Chrome oder Chromium |
| **Modell** | Eine Anmeldung bei OpenRouter, der API-Schlüssel eines OpenAI-kompatiblen Anbieters oder ein lokaler Modellserver | Ebenso | Ebenso |

## Haftungsausschluss

Mibo ist Software, die Sie auf Ihrem eigenen Computer ausführen. Sie wird „wie besehen“ und ohne jegliche Gewährleistung bereitgestellt; die Autoren haften nicht für Schäden, gleich welcher Art, die aus ihrer Nutzung entstehen. Der Modellanbieter Ihrer Wahl erhält, was Mibo ihm sendet; dafür gelten dessen Bedingungen. Für Websites und Programme, in denen Mibo handelt, gelten weiterhin deren Bedingungen, und für Ihre Konten bleiben Sie selbst verantwortlich. Skills, MCP-Server und empfohlene Inhalte stammen von Dritten; Mibo überprüft sie nicht und macht sie sich nicht zu eigen. Dies ist keine Rechtsberatung.

## Lizenz

[Apache License 2.0](../../LICENSE). Code von Dritten behält seine eigene Lizenz ([NOTICE](../../NOTICE)); die Porträts der Figuren stehen unter CC BY-NC-SA 4.0 ([Einzelheiten](../../mibo/static/characters/LICENSE.md)). Die Änderungen sind im [Änderungsprotokoll](../../CHANGELOG.md) (Englisch) aufgeführt.

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Lizenz: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)
