<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <b>Deutsch</b> · <a href="README.pt-BR.md">Português</a> · <a href="README.ru.md">Русский</a></sub></p>

<p align="center"><img src="../../mibo/static/app.png" alt="" width="80" height="80"></p>

<h1 align="center">Mibo</h1>

<p align="center"><b>Ein quelloffener persönlicher KI-Agent für Ihren Computer</b></p>

<p align="center">Mibo erstellt Dokumente, ordnet Dateien, recherchiert im Web und führt Aufgaben nach Zeitplan aus.<br>Unter Windows arbeitet es auch in Ihrem Browser und in anderen Programmen und zeigt Ihnen auf dem Bildschirm, wohin Sie klicken.</p>

<p align="center"><a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="windows-dark.svg"><img src="windows.svg" alt="Für Windows herunterladen" height="46"></picture></a>&nbsp;&nbsp;<a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="mac-dark.svg"><img src="mac.svg" alt="Für macOS herunterladen" height="46"></picture></a></p>

<p align="center"><sub>Windows 10 und 11 · macOS mit Apple-Chip · <a href="#aus-dem-quellcode-ausführen">Linux aus dem Quellcode</a> · Kostenlos · Apache License 2.0</sub></p>

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="Das Mibo-Fenster auf Englisch. Links die Bitte um eine Präsentation aus den Umsätzen des vierten Quartals im Ordner „Dokumente“ und die Antwort mit der fertigen Datei. Rechts die Folien: ein Titelblatt, die Ergebnisse in Zahlen und ein Diagramm nach Monaten." width="100%"></picture><br><sub>Mibo unter Windows auf Englisch, mit Beispielinhalten</sub></p>

## Funktionen

**Dokumente**<br>
Erstellt Präsentationen, Word-Dokumente, Arbeitsmappen und Diagramme in eigener Gestaltung, alle in Office bearbeitbar. Ergänzt vorhandene Präsentationen und Vorlagen. Weder Office noch Python ist erforderlich.

**Dateien**<br>
Sucht, ordnet und bearbeitet Dateien auf Ihrem Computer. Jede Antwort führt ihre Änderungen auf, die sich rückgängig machen lassen.

**Browser und Desktop-Programme (Windows)**<br>
Füllt Formulare aus, vergleicht Seiten und erledigt andere Aufgaben in Ihrem eigenen Browser, in dem Sie bereits angemeldet sind, und in installierten Programmen. Eine kleine Leiste oben auf dem Bildschirm nennt den aktuellen Schritt und hält die Arbeit jederzeit an. Getestet mit Edge, Chrome und Firefox.

**Anleitung auf dem Bildschirm (Windows)**<br>
Zeigt mit Linien, Pfeilen und kurzen Hinweisen über dem Fenster, das Sie gerade verwenden, wohin Sie klicken und was Sie eingeben. Sie führen jeden Schritt selbst aus und können den Rest Mibo überlassen.

<p align="center"><img src="works-en.webp" alt="Mibo füllt im Browser das Formular einer Bibliothek für einen Besprechungsraum aus. Die Leiste oben nennt den aktuellen Schritt und hat eine Schaltfläche zum Anhalten." width="410"> <img src="shows-en.webp" alt="Mibo zeigt, wie sich Bibliotheksbücher verlängern lassen: ein Kreis um die Schaltfläche „Renew all“ mit einem kurzen Hinweis. Über die Leiste oben lässt sich der Rest Mibo überlassen." width="410"></p>

**Webrecherche**<br>
Durchsucht das Web, liest Seiten und Dokumente und antwortet mit Links zu den Quellen. Ein Konto bei einem Suchdienst ist nicht erforderlich.

**Geplante Aufgaben**<br>
Führt Aufgaben zu festgelegten Zeiten aus, überwacht Webseiten, Preise und Ordner auf Änderungen und liefert die Ergebnisse im Chat oder auf Ihr Telefon.

<p align="center"><img src="files-en.webp" alt="Ein nach Typ sortierter Download-Ordner: elf verschobene Dateien, einzeln aufgeführt, mit der Möglichkeit, dies rückgängig zu machen" width="410"> <img src="schedule-en.webp" alt="Eine tägliche Nachrichtenübersicht: die geplante Aufgabe und ihr erstes Ergebnis am nächsten Morgen mit Links zu den Quellen" width="410"></p>

**Schnellzugriff**<br>
Öffnet sich über jedem Programm mit Strg+Alt+Leertaste unter Windows oder ⌃⇧Leertaste auf dem Mac.

**Gedächtnis**<br>
Bewahrt Fakten und Pläne aus Ihren Unterhaltungen für spätere Aufgaben auf. Einträge lassen sich jederzeit ändern oder löschen.

**Skills und Konnektoren**<br>
Ergänzt Fähigkeiten durch `SKILL.md`-Skills und den Zugriff auf E-Mail, Kalender, Notizen und andere Dienste durch MCP-Konnektoren.

**Agenten und Figuren**<br>
Unterstützt mehrere Agenten, jeden mit eigenen Anweisungen und Unterhaltungen. Weitere Figuren lassen sich als Pakete hinzufügen oder mit dem [Figuren-Designkit](../../docs/character-kit/README.md) (Englisch) selbst gestalten.

## Datenschutz und Sicherheit

- **Lokale Speicherung:** Unterhaltungen, Gedächtnis und Anmeldungen werden auf Ihrem Computer gespeichert. Ein Mibo-Konto ist nicht erforderlich.
- **Datenübertragung:** Was für eine Antwort nötig ist, wird an den von Ihnen gewählten Modellanbieter gesendet. Bei einem lokalen Modell bleibt es auf Ihrem Computer. [Daten und Netzwerk](../../.github/SECURITY.md) (Englisch)
- **Prüfung von Aktionen:** Aktionen, die nur lesen oder umkehrbar sind, werden direkt ausgeführt. Alle anderen durchlaufen zuerst eine getrennte Prüfung. Sie erhält Ihren Auftrag und die Aktion, nicht den vollständigen Text der gelesenen Seiten und Dateien.
- **Bestätigung:** Zahlungen, endgültige Löschungen, Änderungen an der Kontosicherheit, das Gewähren von Zugriff, die Weitergabe persönlicher Daten und rechtsverbindliche Übermittlungen müssen Sie jedes Mal bestätigen.
- **Zugangsdaten:** Mibo gibt keine Passwörter, Bestätigungscodes oder Zahlungsdaten ein. Diese Schritte übernehmen Sie.
- **Rückgängig machen:** Dateiänderungen lassen sich bis zu 30 Tage lang rückgängig machen. Nicht wiederherstellbare Dateien werden aufgeführt.

Die Prüfungen führt das von Ihnen gewählte Modell durch; sie können Fehler enthalten. In Ihrem Browser kann Mibo alle Konten verwenden, bei denen Sie angemeldet sind, und es sieht nicht, was eine Seite im Hintergrund sendet. Kontrollieren Sie die Ergebnisse wichtiger Aufgaben. [Berechtigungen und Prüfregeln](RULES.de.md)

## Modelle und Kosten

Mibo ist kostenlos. Für die Nutzung der Modelle gelten die Bedingungen und Preise des von Ihnen gewählten Anbieters.

| Verbindung | Kosten und Voraussetzungen |
|---|---|
| **API-Schlüssel** | Abrechnung durch den Anbieter; in Mibo lässt sich ein Monatslimit festlegen. Die App führt 16 Anbieter nach Namen auf und akzeptiert jede andere OpenAI-kompatible Adresse. Gemini, Groq, OpenRouter und Zhipu GLM bieten ein Freikontingent. |
| **Kontoanmeldung** bei OpenAI oder OpenRouter | OpenAI: erfordert ChatGPT Go, Plus, Pro oder Business; die Nutzung zählt zu den Limits des Abonnements. OpenRouter: kostenlose Modelle mit 50 Anfragen pro Tag. Eine Aufgabe kann mehrere Anfragen verbrauchen, und einige Anbieter speichern die empfangenen Daten. |
| **Lokales Modell** in LM Studio oder Ollama | Kostenlos. Erfordert eine Kontextlänge von mindestens 32.000. |

Alle Funktionen außer Unterhaltung und Websuche erfordern ein Modell, das Werkzeugaufrufe unterstützt.

## Installation

1. Laden Sie die [neueste Version](https://github.com/wangkant/mibo/releases/latest) herunter und öffnen Sie sie.
   - **Windows**<br>
     Das Installationsprogramm hat keine Codesignatur: Wenn SmartScreen es blockiert, wählen Sie **Weitere Informationen** und dann **Trotzdem ausführen**.
   - **macOS**<br>
     Ziehen Sie `mibo.app` in den Ordner „Programme“. Die App ist nicht notarisiert: Wählen Sie beim ersten Öffnen **Dennoch öffnen** unter Systemeinstellungen › Datenschutz & Sicherheit.
2. Verbinden Sie auf dem ersten Bildschirm ein Modell.
3. Geben Sie eine Aufgabe ein, zum Beispiel `Sortiere meinen Download-Ordner nach Typ`.

Die Versionen werden [von GitHub Actions aus diesem Repository erstellt](https://github.com/wangkant/mibo/actions/workflows/release.yml). Neue Versionen werden in der App angeboten. Ihre Daten liegen im Ordner `mibo` in Ihrem Benutzerordner und bleiben bei der Deinstallation erhalten, sofern Sie nicht das Löschen wählen.

### Systemvoraussetzungen

| Plattform | Voraussetzungen | Browser, Desktop-Programme und Anleitung auf dem Bildschirm |
|---|---|---|
| **Windows** | Windows 10 oder 11, x64. Keine Administratorrechte erforderlich. | Unterstützt |
| **macOS** | Apple-Chip | Nicht unterstützt |
| **Linux** | Python 3.10–3.14, [aus dem Quellcode](#aus-dem-quellcode-ausführen) | Nicht unterstützt |

Geplante Aufgaben laufen, während Mibo läuft. Eine verpasste Aufgabe wird einmal ausgeführt, sobald Mibo wieder verfügbar ist.

### Aus dem Quellcode ausführen

<details>
<summary>Anleitung für Linux und macOS</summary>

<br>

Installieren Sie unter Debian und Ubuntu zuerst die erforderlichen Systempakete:

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Installieren und starten Sie dann Mibo:

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

</details>

## Dokumentation

[Änderungsprotokoll](../../CHANGELOG.md) (Englisch) · [Berechtigungen und Prüfregeln](RULES.de.md) · [Sicherheitsrichtlinie und Datenflüsse](../../.github/SECURITY.md) (Englisch)

## Mitwirken

Melden Sie Probleme und schlagen Sie Funktionen unter [Issues](https://github.com/wangkant/mibo/issues) vor. Entwicklungsumgebung und Tests beschreibt der [Leitfaden für Beiträge](../../.github/CONTRIBUTING.md) (Englisch). Melden Sie Sicherheitslücken vertraulich, wie in der [Sicherheitsrichtlinie](../../.github/SECURITY.md) (Englisch) beschrieben.

## Lizenz

Copyright Qiankang (Kant) Wang. Mibo steht unter der [Apache License 2.0](../../LICENSE). Für Komponenten Dritter gelten [deren eigene Lizenzen](../../NOTICE), für die Bilder der Figurenpakete gilt [CC BY-NC-SA 4.0](../../data/characters/README.md). Mibo wird ohne jede Gewährleistung „wie besehen“ bereitgestellt. Es ist ein unabhängiges Projekt und steht in keiner Verbindung zu den auf dieser Seite genannten Unternehmen.

<a href="https://github.com/wangkant/mibo/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a> <a href="https://github.com/wangkant/mibo/releases/latest"><img src="https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release" alt="Release"></a>
