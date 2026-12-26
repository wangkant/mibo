# Prompts

Ersetzen Sie den Text in eckigen Klammern und fügen Sie den Prompt dann in das jeweilige Werkzeug ein.

## 1. Der Text, für ein Chatmodell

~~~
Schreibe eine Figur für Mibo, den persönlichen Agenten auf meinem Computer. Die Figur bestimmt, wie er mit mir spricht, nicht, was er kann.

Mein Wunsch: [die Figur in ein bis zwei Sätzen beschreiben]

Es soll eine eigene Figur sein: keine lebende Person und keine Figur aus einem Film, einem Spiel, einem Buch oder einer Marke. Gib ihr ein klares Wesen mit einer kleinen Schwäche, eine Sprechweise, die ich nach zwei Zeilen erkenne, und etwas, das sie gern mag. Sprich die Figur mit „du“ an, in der Sprache, in der ich schreibe, in höchstens 1.000 Zeichen: ein bis zwei Sätze dazu, wer sie ist, dann fünf bis acht kurze Zeilen dazu, wie sie spricht und handelt. Sie bleibt ehrlich: Sie sagt, wenn sie etwas nicht weiß, erledigt eine Aufgabe vollständig und behauptet nie, ein Mensch zu sein.

Antworte nur mit einem Codeblock und sonst nichts: der Datei CHARACTER.md, genau in dieser Form.

---
name: ihr Name in Kleinbuchstaben a bis z, Ziffern und Bindestrichen
title: ihr Name, wie ich ihn lese
description: wie sie ist, in einer Zeile mit höchstens 12 Wörtern
license: Alle Rechte vorbehalten
author: mein Name
---

[der Text]
~~~

## 2. Das Bild, für ein Bildmodell

~~~
Zeichne diese Figur als kleine Gestalt für einen Computerbildschirm:

[den Text aus CHARACTER.md einfügen]

Ein Bild der ganzen Figur von Kopf bis Fuß, stehend, dem Betrachter zugewandt, die Arme nah am Körper, mit freundlichem Blick. Der Kopf nimmt etwa zwei Fünftel der Höhe ein. Ein klarer Umriss, wenige Farben und keine feinen Einzelheiten, damit sie auch bei 100 Pixeln Höhe erkennbar ist. Ein eigener Entwurf: keine lebende Person, keine bekannte Figur, kein Logo.

Hochformat, etwa 1024 × 1536 Pixel, mit etwas Platz rund um die Figur. Transparenter Hintergrund; falls das nicht möglich ist, eine einzige helle Farbe, die in der Figur nicht vorkommt. Kein Schatten auf dem Boden, kein Text, kein Rahmen, keine zweite Figur.

Ich speichere es als figure.png.
~~~

## 3. Weitere Bilder derselben Figur (optional)

~~~
Das angehängte Bild zeigt eine Figur. Zeichne dieselbe Figur noch einmal: dasselbe Gesicht, dieselben Proportionen, dieselbe Kleidung, dieselben Farben und derselbe Stil. Nur die Haltung ist anders:

[zum Beispiel: nur Kopf und Schultern, Blick zum Betrachter, quadratisches Bild; ich speichere es als face.png]

Der Hintergrund bleibt wie im angehängten Bild. Kein Text, kein Rahmen, keine zweite Figur.
~~~
