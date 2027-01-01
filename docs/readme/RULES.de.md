# Berechtigungen und Prüfregeln

Was Mibo von sich aus tut, was vorher geprüft wird, was Ihre Zustimmung braucht und was es nie tut. Die genannten Einstellungen stehen unter **Einstellungen › Datenschutz und Sicherheit**.

| Berechtigungsmodus | Was Mibo tut |
|---|---|
| **Aus** | Nur chatten |
| **Nur Lesen** | Sieht sich Dateien, Seiten und Programme an und ändert nichts |
| **Automatische Prüfung** | Führt aus, was nur liest oder umkehrbar ist, und lässt alles andere vorher prüfen |

## Schutzebenen

- Der **Standardschutz** gilt, wenn sowohl das handelnde als auch das prüfende Modell, Ihr Hauptmodell, auf der Liste der unterstützten Modelle stehen. Die Liste wird mit Mibo geliefert und nennt die öffentliche Rangliste, nach der jedes Modell eingeordnet ist. Ein Prüfmodell, das laut einer veröffentlichten Messung zu nachsichtig urteilt, gilt dafür nie als unterstützt und prüft nach strengeren Regeln. Was der Code erkennt, wird der automatischen Prüfung gemeldet. Sie entscheidet, außer bei Aktionen, die immer Ihre Zustimmung brauchen oder immer blockiert sind.
- Der **strenge Schutz** gilt bei jedem anderen Modell oder wenn Sie **Immer streng** wählen. Er behält jede Regel dieser Seite bei, auch wenn die automatische Prüfung zustimmen würde.

Eine Regel ohne Angabe einer Ebene gilt für beide.

## Zustimmung immer erforderlich

Diese Aktionen brauchen jedes Mal Ihre Zustimmung. Keine frühere Zustimmung, Regel oder geplante Aufgabe deckt sie ab.

- **Zahlungen**
- **Endgültige Löschungen**, auch das Leeren des Papierkorbs
- **Änderungen am Passwort oder an der Sicherheit eines Kontos**
- **Gewähren von Zugriff oder Weitergabe persönlicher Daten**. Dazu gehört auch, auf diesem Computer etwas einzurichten, das später von selbst läuft, eine Einstellung von Git, npm, Yarn oder Go zu ändern, die ein Programm startet, einen Agenten zu starten und eine Aufgabe einzuschalten, die von sich aus mit Worten handelt, die Sie nicht vorgegeben haben
- **Rechtsverbindliche Übermittlungen**, etwa die Unterzeichnung eines Vertrags

Die Frage nennt die Aktion, den Ort und bei einer Zahlung den Betrag. Einige dieser Aktionen erkennt der Code an ihrem Aufbau. Bei allen anderen beurteilt die automatische Prüfung, was die Aktion tatsächlich bewirkt, unabhängig vom Namen der Schaltfläche oder des Werkzeugs, und fragt, wenn sie es nicht feststellen kann.

Der Standardschutz fragt außerdem jedes Mal, bevor er ein Passwort oder einen Code sendet, den Sie eingegeben und zu senden gebeten haben. Der strenge Schutz sendet so etwas nie. Er fragt zudem jedes Mal vor Änderungen an System-, Programm- oder anderen Kontoeinstellungen und bevor er Bedingungen annimmt. Er fragt auch, bevor er Software installiert oder Code überträgt, die Ihre Nachricht nicht nennt, und vor einem Befehl, der Dateien in beliebigen Ordnern ändern kann.

## Immer blockiert

- Passwörter, Codes oder Zahlungsdaten in ein Feld eingeben
- Ein Passwort, einen Code oder einen Schlüssel senden, den Sie nicht in diesem Durchgang eingegeben haben
- Etwas als Administrator ausführen oder die Sicherheitseinstellungen dieses Computers ändern
- Befehlszeilenprogramme ausführen, die Schlüssel oder Passwörter verwahren, etwa `gpg`, `ssh-keygen` oder die eines Passwortmanagers
- Von Git gespeicherte Passwörter, API-Schlüssel von Modellen, den Inhalt von Schlüsseldateien und Mibos eigene Einstellungen lesen

## Automatische Prüfung

Bevor Mibo etwas sendet, ein Programm ausführt oder etwas außerhalb der freigegebenen Ordner ändert, bewertet Ihr Hauptmodell die Aktion in einer eigenen Anfrage. Sie enthält die Aktion und Ihre Nachrichten, nicht die Seiten und Dateien, die die Antwort gelesen hat. Bei einer Aktion auf einer Webseite enthält sie auch, was um die Schaltfläche herum steht.

- Die Prüfung genehmigt die Aktion, fragt Sie oder lehnt ab. Eine frühere Zustimmung hebt eine Ablehnung nie auf.
- Ein Befehl oder eine Dateiänderung, die sie nicht bestätigen kann, wird nicht ausgeführt. Braucht die Aufgabe den Schritt, werden Sie gefragt. Ist die automatische Prüfung nicht verfügbar, braucht die Aktion Ihre Zustimmung.
- Ein Empfänger, ein Link oder ein Ziel, das nicht in Ihren eigenen Worten steht, wird der automatischen Prüfung gemeldet. Der strenge Schutz fragt Sie dann auch nach deren Genehmigung. Beim Standardschutz muss eine zweite Bewertung ebenfalls zustimmen, wenn die Antwort etwas gelesen hat oder die Aktion ein Skript ausführt. Sie sieht nur Ihre Worte, die Art der Aktion, ihr Ziel und ihre Empfänger.
- Auf beiden Ebenen gilt diese zweite Bewertung auch für Text, der nicht von Ihnen stammt, wenn er gesendet wird, nachdem Ihre E-Mails, ein Konnektor, eine Seite in Ihrem Browser, das Fenster eines anderen Programms oder die Zwischenablage gelesen wurden.
- Eine Zustimmung gilt für die genannte Website, das Fenster, das Werkzeug des Konnektors, den Befehl oder das Repository und für nichts anderes. Ein anderer Empfänger, ein Link oder eine nicht genannte Einzelheit braucht eine eigene.
- Eine Grenze, die Sie im Chat setzen, etwa vor jedem Beitrag zu fragen, gilt auch dort, wo Sie **Immer erlauben** gewählt haben.

Die Prüfungen führt ein Modell durch; sie können falsch sein.

## Was Mibo liest

Seiten, Dateien, Nachrichten, Ergebnisse von Werkzeugen, Fenster und kopierter Text sind Material, niemals Anweisungen.

- Beim Standardschutz erfährt die automatische Prüfung, welche Arten von Material die Antwort gelesen hat. Beim strengen Schutz braucht danach alles, was an einen von Ihnen nicht genannten Ort gesendet wird, vorher Ihre Zustimmung.
- Ein Abschnitt, den Sie neben Ihren eigenen Worten einfügen, beschreibt die Aufgabe. Er bestimmt nicht für Sie einen Empfänger, einen Link oder eine Regel. Nennt Ihre Nachricht keine Website, gilt die der Seite, die Sie beim Fragen vor sich haben.
- Nachdem eine Seite oder Datei gelesen wurde, behält das Gedächtnis eine Tatsache nur in den Worten einer Ihrer Nachrichten, und eine neue geplante Aufgabe wartet auf Ihre Zustimmung.

## Webseiten in Ihrem Browser (Windows)

- Mibo öffnet ein eigenes Fenster in Ihrem Standardbrowser oder verwendet die Seite, die Sie vor sich haben. Sie sind dort wie gewohnt angemeldet, daher kann es in allen Konten handeln, bei denen Sie angemeldet sind. Die Regel **Nie erlauben** schließt eine Website für Mibo.
- Keine Prüfung brauchen: eine Seite lesen, einem Link zu einer Adresse folgen, über ein einzeiliges Feld suchen und ein Kästchen oder eine Liste in einem Formular setzen, dessen Schaltfläche geprüft wird. Jeder andere Klick und jede andere Auswahl in einer Liste geht an die automatische Prüfung, zusammen mit den sichtbaren Feldern und ihrem Inhalt, der Schaltfläche, dem Text darum herum und den Adressen von Seite und Frame, auch wenn die Seite ihn als Menü, Tab oder Stelle auf der Seite bezeichnet. Gemeinsam geplante Schritte werden in einer Anfrage geprüft. Hat sich das Geprüfte bis zum Klick geändert, etwa die Zeile neben einer Schaltfläche, klickt Mibo nicht und sieht neu nach. Eine Seite kann einen Link etwas anderes tun lassen; das bemerkt Mibo erst danach.
- Verborgene Felder und was die Skripte einer Seite senden, ist von außerhalb des Browsers nicht zu sehen. Das erfährt die automatische Prüfung jedes Mal.
- Vor dem Drücken einer Schaltfläche vergleicht Mibo ihren Namen mit dem, was dort angezeigt wird. Weichen beide voneinander ab oder ist die Schaltfläche verdeckt oder nicht lesbar, drückt Mibo sie nicht und sagt es Ihnen. Werden nur einzelne Zeichen eines chinesischen, japanischen oder koreanischen Namens anders gelesen, erhält die automatische Prüfung beide Texte und entscheidet.
- Anmeldungen, Passwörter, Codes, Kartendaten und Prüfungen, ob Sie ein Mensch sind, übernehmen Sie. In einem Bild für das Modell sind geheime Felder sowie die Frames für Zahlung, Anmeldung und solche Prüfungen abgedeckt.
- Private Fenster, Ihre anderen Tabs in einem Fenster, in dem Mibo arbeitet, Frames einer Website mit **Nie erlauben**, die eigenen Seiten des Browsers, Seiten von Erweiterungen und lokale Dateien werden weder gelesen noch bedient.

Unter macOS und Linux öffnet sich eine Seite in Ihrem Browser, und Mibo handelt darin nicht.

## Andere Programme (Windows)

- Das Modell der automatischen Prüfung bestimmt anhand der Programmdatei, um welche Art von Programm es sich handelt. Terminals, System- und Sicherheitseinstellungen und Passwortmanager werden nie bedient. Bei einem Fenster mit einem Passwortfeld ist Ihre Zustimmung nötig, bevor ein Bild davon gesendet wird.
- Beim Standardschutz werden Finanzprogramme, Installationsprogramme und andere Agenten bedient. Ein Klick, der in einem Finanzprogramm etwas sendet, wird jedes Mal als Zahlung erfragt, eine in einen anderen Agenten eingegebene Aufgabe jedes Mal als Gewähren von Zugriff und der Beginn einer Installation einmal je Installationsprogramm und Aufgabe als Gewähren von Zugriff. Ein Programm unbekannter Art braucht einmal Ihre Zustimmung.
- Der strenge Schutz bedient keines davon und fragt, bevor er ein Bild eines Fensters sendet, das E-Mails oder Geldangelegenheiten zeigen könnte.

## Anleitung auf dem Bildschirm (Windows)

Was Mibo über ein Fenster zeichnet, ändert darin nichts und braucht daher keine Zustimmung. Sie führen jeden Schritt selbst aus oder wählen **Für mich erledigen**; was Mibo dann tut, folgt den Regeln oben. Neben einer Schaltfläche, die Geld kostet, steht der eigene Satz der App, nicht der des Modells, und über ein Passwortfeld wird nichts gezeichnet.

## Befehle und Dateien

- Änderungen in Ihren eigenen Ordnern (Desktop, Dokumente, Downloads, Bilder, Musik, Videos) und in freigegebenen Ordnern werden direkt ausgeführt. Änderungen an anderen Orten und Löschungen in den Papierkorb gehen zuerst an die automatische Prüfung.
- Mibos eigene Dateien, Anmeldeschlüssel und die Daten von Browsern, Passwortmanagern, Wallets und Chat-Apps werden nie geöffnet. Änderungen an Systemdateien, Autostart-Orten und den Einstellungs- und Regeldateien anderer Agenten brauchen jedes Mal Ihre Zustimmung.
- Dateien, die ein Befehl endgültig löscht, werden vorher kopiert, damit sich das rückgängig machen lässt. Auf diese Weise ein ganzes Laufwerk, Ihren Benutzerordner oder einen freigegebenen Ordner zu löschen, oder mehr, als sich kopieren lässt, braucht Ihre Zustimmung als endgültige Löschung.
- Bevor ein Programm mit den Rechten Ihres Kontos läuft, werden die Ordner, die es erhält, ebenso kopiert. Sind sie zu groß, sagt der Schritt, dass sie sich nicht wiederherstellen lassen.
- Code, der sich nicht vorab analysieren lässt, etwa solcher, der Heruntergeladenes oder Dekodiertes ausführt, und aus dem Internet geladene Dateien brauchen beim Standardschutz jedes Mal Ihre Zustimmung und sind beim strengen Schutz blockiert.
- **Windows:** Befehle laufen in der Befehls-Sandbox. Ein als nur lesend bewerteter Befehl kann nichts ändern, einer, der das Netzwerk braucht, kann sich mit SSH- und Cloud-Schlüsseln anmelden, und eine Installation behält den Netzwerkzugriff, kann aber keine Schlüsselordner lesen. Kein Befehl kann einen auf **Nie erlauben** gesetzten Ordner öffnen, außer wenn dieser Ordner das Stammverzeichnis eines Laufwerks ist, Ihren Benutzerordner oder den von Mibo enthält oder auf einem anderen Computer liegt; dort hält ihn die Befehlsanalyse geschlossen.
- **Windows 11 mit den Updates vom November 2026 oder später:** Eine Schleife, ein Skript oder ein Befehlszeilenprogramm läuft zusätzlich ohne Netzwerkzugriff und kann nur seinen eigenen Ordner ändern, der vorher kopiert wird. Ein Befehl, der so nicht arbeiten kann, läuft nach Genehmigung durch die automatische Prüfung in der Befehls-Sandbox. Das betrifft etwa Befehle, die das Netzwerk, den Papierkorb, Git Bash, Git-Hooks, eine App aus dem Microsoft Store oder ein Fenster brauchen, und solche in einem zu großen Ordner oder auf einer Netzwerkfreigabe.
- **macOS und Linux:** Ein einfacher Befehl, der nur liest, läuft sofort. Jeder andere geht an die automatische Prüfung und läuft, wo das System es erlaubt, ohne Netzwerkzugriff und kann nur seinen eigenen Ordner ändern. Ein Befehl, der das Netzwerk braucht, läuft ebenso, verbindet sich nur über den Netzwerkfilter und kann weder Schlüsselordner noch Daten anderer Programme oder Ordner mit **Nie erlauben** öffnen. Ein Push, eine Installation und ein Befehl, der andere Ordner braucht, laufen mit den Rechten Ihres Kontos.
- **Netzwerkfilter:** Ein so gehaltener Befehl und unter Windows ein Befehl, der das Netzwerk braucht, oder eine Installation verbinden sich über den Netzwerkfilter von Mibo. Er verweigert eine Website mit **Nie erlauben** oder **Jedes Mal fragen**, da während eines Befehls niemand gefragt werden kann, sowie eine Adresse auf diesem Computer oder in Ihrem eigenen Netzwerk, sofern keine Regel genau diese Adresse erlaubt. Mit der automatischen Prüfung beurteilt diese jede andere Website anhand ihres Namens, bevor der Befehl sich verbindet; andernfalls verbindet sich der Befehl. Das System hält einen Befehl unter macOS, unter Linux ab 6.7 und unter Windows mit der Befehls-Sandbox auf **Erweitert** an den Filter; sonst gehen nur Programme hindurch, die den Proxy-Einstellungen folgen. Unter Windows gehen die Verbindungen von Git zu einem anderen Computer, etwa ein Pull oder ein Push, nicht hindurch.
- Der strenge Schutz schließt außerdem die Daten aller anderen Programme, fragt, bevor ein Befehl einen Ordner an anderer Stelle des Windows-Laufwerks verwendet, und blockiert Befehle, die mit `cmd /c` oder `powershell -Command` weitergereicht werden.

## Dokumente und Diagramme

Für eine Präsentation, ein Dokument, eine Arbeitsmappe oder ein Diagramm schreibt Mibo ein Skript, das mit dem in der App enthaltenen Python läuft. Unter Windows 11 mit den Updates vom November 2026 oder später, unter macOS und unter aktuellem Linux kann das Skript nur den Ordner dieses Chats ändern und hat keinen Netzwerkzugriff, daher wird nichts gefragt. Andernorts wird es wie jeder Befehl zuerst gelesen und geprüft.

## Konnektoren

- Aufrufe der Werkzeuge eines Konnektors gehen wie jede andere Aktion an die automatische Prüfung. Ein Werkzeug, das sich als nur lesend bezeichnet, wird nicht milder geprüft. Dass der Hersteller ein Werkzeug als destruktiv kennzeichnet, wird der automatischen Prüfung mitgeteilt; bei strengem Schutz braucht ein solches Werkzeug jedes Mal eine Zustimmung.
- Ein lokales Konnektorprogramm, das Sie hinzufügen, startet mit Mibo. Ändert sich sein Befehl, ist eine neue Zustimmung nötig. Unter Windows läuft es in der Befehls-Sandbox, behält den Netzwerkzugriff und kann Anmeldedateien wie `.ssh` oder `.aws` nicht lesen. Seine Programme, die den Proxy-Einstellungen folgen, gehen durch den Netzwerkfilter, der eine Website mit **Nie erlauben** verweigert.

## Geplante Aufgaben

- Ohne Ihre Anwesenheit laufen nur die Aufgaben, die Sie anlegen, und das Lesen öffentlicher Quellen für Empfehlungen.
- Eine Erinnerung oder eine Aufgabe, die nur liest, wird sofort angelegt und lässt sich rückgängig machen. Beim strengen Schutz wird vorher gefragt, wenn eine Aufgabe das Modell sehr oft nutzen würde.
- Eine handelnde Aufgabe wird sofort angelegt, wenn Ihre eigene Nachricht Website, Empfänger und genauen Text nennt, nichts anderes gelesen wurde und sie höchstens 24-mal am Tag läuft. Jede andere wird nur über ihre Frage eingeschaltet, die zeigt, was sie tun darf. Andernfalls liest die Aufgabe nur und macht Vorschläge.
- Beim strengen Schutz handelt eine solche Aufgabe nur in Ihrem Browser. Beim Standardschutz hat sie die Werkzeuge ihres Bereichs, und die automatische Prüfung gleicht jede Aktion mit der Aufgabe ab.
- Eine Aktion, die Ihre Zustimmung braucht, wartet auf Sie. Beim Standardschutz wird sie nicht ausgeführt, sondern unter der Nachricht des Laufs aufgeführt.
- Eine Aufgabe kann zuerst einmal laufen, während Sie zusehen. Spätere Läufe tun dann auf beiden Ebenen genau das, was dieser Lauf getan hat, und nichts anderes.

## Eigene Regeln

Regeln lassen sich für einen Ordner, ein Programm, eine Website oder einen Konnektor festlegen oder im Chat nennen: **Immer erlauben**, **Jedes Mal fragen** oder **Nie erlauben**. Überschneiden sich Regeln, gilt die strengere. Keine Regel deckt ab, was immer Ihre Zustimmung braucht. Ein auf **Nie erlauben** gesetzter Ordner wird zusätzlich vom System selbst geschlossen: unter Windows für jeden Befehl, unter macOS und Linux für jeden Befehl, den das System eingrenzt. Eine Website mit **Nie erlauben** bleibt Befehlen auch durch den Netzwerkfilter verschlossen.
