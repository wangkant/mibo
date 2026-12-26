# Prompts

Replace what is in square brackets, then paste a prompt into the tool.

## 1. The text, for a chat model

~~~
Write a character for Mibo, the personal agent on my computer. The character decides how it talks to me, not what it can do.

My wish: [describe the character in a sentence or two]

Make it a character of its own: no living person, and no figure from a film, a game, a book or a brand. Give it a clear nature with one small weakness, a way of talking that I recognize within two lines, and something it is fond of. Speak to the character as "you", in the language I write in, in at most 1,000 characters: one or two sentences on who it is, then five to eight short lines on how it talks and acts. It stays honest: it says when it does not know something, does a task completely, and never claims to be human.

Answer with one code block and nothing else: the file CHARACTER.md, in exactly this form.

---
name: its name in lowercase letters a to z, digits and hyphens
title: its name as I read it
description: what it is like, in one line of at most 12 words
license: All rights reserved
author: my name
---

[the text]
~~~

## 2. The picture, for an image model

~~~
Draw this character as a small figure for a computer screen:

[paste the text of CHARACTER.md]

One picture of the whole figure from head to feet, standing, facing the viewer, arms close to the body, with a friendly look. The head is about two fifths of the height. A clear outline, few colors and no fine detail, so that it is recognized at 100 pixels tall. An original design: no living person, no known figure, no logo.

Upright format, about 1024 × 1536 pixels, with some space round the figure. Transparent background; if that is not possible, one flat light color that does not occur in the figure. No shadow on the ground, no text, no frame, no second figure.

I will save it as figure.png.
~~~

## 3. Further pictures of the same figure (optional)

~~~
The attached picture shows a character. Draw the same character again: the same face, proportions, clothes, colors and style. Only the pose is different:

[for example: the head and shoulders alone, looking at the viewer, in a square picture; I will save it as face.png]

The background stays as it is in the attached picture. No text, no frame, no second figure.
~~~
