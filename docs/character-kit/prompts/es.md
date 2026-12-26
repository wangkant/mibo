# Prompts

Sustituya lo que está entre corchetes y pegue el prompt en la herramienta correspondiente.

## 1. El texto, para un modelo de chat

~~~
Escribe un personaje para Mibo, el agente personal de mi ordenador. El personaje decide cómo me habla, no lo que sabe hacer.

Mi deseo: [describir el personaje en una o dos frases]

Debe ser un personaje original: ni una persona viva ni una figura de una película, un juego, un libro o una marca. Dale un carácter claro con una pequeña debilidad, una forma de hablar que yo reconozca en dos líneas y algo que le guste. Dirígete al personaje de «tú», en el idioma en que escribo, con 1000 caracteres como máximo: una o dos frases sobre quién es y después de cinco a ocho líneas cortas sobre cómo habla y actúa. Es honesto: dice cuándo no sabe algo, termina por completo lo que se le encarga y nunca afirma ser humano.

Responde solo con un bloque de código y nada más: el archivo CHARACTER.md, exactamente con esta forma.

---
name: su nombre en minúsculas de la a a la z, dígitos y guiones
title: su nombre tal como lo leo
description: cómo es, en una línea de 12 palabras como máximo
license: Todos los derechos reservados
author: mi nombre
---

[el texto]
~~~

## 2. La imagen, para un modelo de imágenes

~~~
Dibuja este personaje como una figura pequeña para la pantalla de un ordenador:

[pegar el texto de CHARACTER.md]

Una sola imagen de la figura completa, de la cabeza a los pies, de pie, mirando al espectador, con los brazos cerca del cuerpo y expresión amable. La cabeza ocupa unos dos quintos de la altura. Contorno claro, pocos colores y ningún detalle fino, para que se reconozca a 100 píxeles de alto. Un diseño original: ni una persona viva, ni una figura conocida, ni un logotipo.

Formato vertical, unos 1024 × 1536 píxeles, con algo de espacio alrededor de la figura. Fondo transparente; si no es posible, un solo color claro y liso que no aparezca en la figura. Sin sombra en el suelo, sin texto, sin marco y sin una segunda figura.

La guardaré como figure.png.
~~~

## 3. Más imágenes de la misma figura (opcional)

~~~
La imagen adjunta muestra un personaje. Dibuja otra vez el mismo personaje: la misma cara, las mismas proporciones, la misma ropa, los mismos colores y el mismo estilo. Solo cambia la pose:

[por ejemplo: solo la cabeza y los hombros, mirando al espectador, en una imagen cuadrada; la guardaré como face.png]

El fondo es el mismo que en la imagen adjunta. Sin texto, sin marco y sin una segunda figura.
~~~
