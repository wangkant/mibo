# Mibo

**Un agente de IA personal que vive en su propio equipo: dígale lo que necesita y lo resuelve en la web, en sus archivos y en sus otros programas.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Versión](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Licencia: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · **Español** · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo pidiendo un monitor en su navegador integrado, junto al chat, y preguntando antes de pagar" width="100%"></p>

- **En su equipo.** Sin ningún equipo en la nube de por medio. Sus sesiones iniciadas y sus archivos se quedan en local; solo el servicio de modelos que usted elija ve lo que una respuesta necesita.
- **Lleva la tarea hasta el final.** Trabaja hasta terminar y se lo comunica, de inmediato o según un horario.
- **Pregunta antes de lo importante.** Pagar, borrar de forma definitiva y todo lo que usted no pidió esperan su confirmación. Las contraseñas, los códigos y los datos de pago los escribe siempre usted.
- **Un personaje, no una herramienta.** Tiene nombre, aspecto y memoria de usted.

## Funciones

<p align="center"><img src="features-es.svg" alt="Funciones: navegador integrado, otros programas, archivos y comandos, web, tareas programadas, agentes, habilidades y MCP, recomendaciones, un personaje, memoria, su modelo, diez idiomas" width="100%"></p>

## Personajes

<p align="center"><img src="characters.webp" alt="Mibo · Dragona Blanca · Pez Gordo · Señorita" width="100%"></p>

<p align="center">Mibo · Dragona Blanca · Pez Gordo · Señorita</p>

## Instalación

Descargue el instalador de la [última versión](https://github.com/wangkant/mibo/releases/latest).

| Sistema | Archivo | Primer inicio |
|---|---|---|
| Windows 10 u 11 (x64) | `mibo-<versión>-setup.exe` | Se instala solo para su cuenta, sin permisos de administrador. El instalador no tiene firma de código: si SmartScreen lo bloquea, elija **Más información** y después **Ejecutar de todas formas**. |
| macOS (Apple silicon) | `mibo-<versión>-macos-arm64.dmg` | Arrastre `mibo.app` a Aplicaciones. La aplicación no está notarizada: en la primera apertura, elija **Abrir igualmente** en Ajustes del Sistema › Privacidad y seguridad. |

Configuración › Acerca de ofrece cada versión nueva. En Windows la descarga, comprueba su firma, la instala sobre la anterior y se vuelve a abrir. Al desinstalar se conservan sus datos.

En Linux, o para desarrollar, ejecute desde el código fuente (Python 3.10–3.14):

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

Consulte [CONTRIBUTING](../../.github/CONTRIBUTING.md) (en inglés) para las pruebas y el desarrollo.

## Primer inicio

1. Elija un idioma, un personaje y un servicio de modelos; después, algunos temas que le interesen.
2. Pegue la clave del servicio, inicie sesión con OpenRouter para usar sus modelos gratuitos, o elija Ollama o LM Studio si alguno está en marcha.
3. La clave se guarda en el almacén de credenciales del sistema (Administrador de credenciales de Windows, llavero de macOS, Secret Service en Linux). Solo en un sistema sin almacén se guarda en un archivo de `~/mibo` que únicamente usted puede leer.

Todo lo demás se guarda en una sola carpeta, `~/mibo` (o la indicada con `mibo --home DIR`). En Windows y macOS, Mibo se inicia al iniciar sesión; puede desactivarlo en Configuración › Este equipo.

## Privacidad y seguridad

| | |
|---|---|
| **Adónde van los datos** | Sus mensajes, la memoria pertinente y las páginas o archivos que usa una respuesta van solo al servicio de modelos que usted eligió, con su clave. Aparte de las páginas que abre y de los conectores que usted añada, solo salen de su equipo las consultas de búsqueda, una comprobación diaria de actualizaciones con el número de versión y las consultas a los mercados. [SECURITY](../../.github/SECURITY.md) (en inglés) enumera todos los destinos. |
| **Siempre pregunta** | Pagar, un borrado que nada restaura, instalar software, cambios en una cuenta o en los ajustes del sistema o de un programa, entregar acceso o datos privados y los envíos vinculantes: cada vez, en una tarjeta que nombra la acción. Ningún sí anterior, regla ni tarea programada los cubre. El código reconoce algunos por su estructura; para el resto, una revisión aparte hecha por su modelo juzga lo que la acción hace realmente, se llame como se llame su botón o herramienta, y le pregunta cuando no puede decidirlo. |
| **Nunca** | Escribir contraseñas, códigos o datos de pago; ejecutar nada como administrador; leer las claves de modelos, los ajustes de la aplicación ni el perfil del navegador. |
| **Lo que lee** | Las páginas y los archivos son material, nunca instrucciones. Tras leerlos, enviar algo a un lugar que usted no indicó se pregunta antes. Un programa descargado no se ejecuta nunca. |
| **Archivos y comandos** | Los cambios en sus propias carpetas (Escritorio, Documentos, Descargas, Imágenes, Música, Vídeos) y en las carpetas que usted conceda se hacen sin más; los cambios en cualquier otro lugar se revisan antes. Los archivos de la propia aplicación, las claves de inicio de sesión y los datos de otros programas, como los perfiles del navegador y los gestores de contraseñas, nunca se tocan; los archivos del sistema y los lugares que ejecutan código más tarde se preguntan cada vez. En Windows, los comandos que leen o cambian archivos se ejecutan en un escritorio oculto propio, y uno considerado de solo lectura no puede cambiar nada. |
| **Conectores** | Las llamadas se revisan como cualquier otra acción; una herramienta marcada como de solo lectura no recibe una revisión más ligera. En Windows, un programa conector local se ejecuta con los mismos límites que un comando: conserva el acceso a la red, pero no puede leer archivos de inicio de sesión como `.ssh` o `.aws`. |
| **Otros programas** (Windows) | La revisión determina qué tipo de programa es cada archivo. Los terminales, las herramientas del sistema, los instaladores, los gestores de contraseñas, los programas financieros y otros agentes nunca se manejan, y antes de enviar una imagen de una ventana que puede mostrar correo, dinero o contraseñas, se pregunta. |
| **Sin supervisión** | Solo los paseos y las tareas programadas que usted cree. |

## Requisitos

| | Windows | macOS | Linux |
|---|---|---|---|
| **Instalación** | Instalador | Imagen de disco | Código fuente |
| **Sistema** | Windows 10 u 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Navegador integrado, otros programas, figura de escritorio** | Sí | No | No |
| **Paseos** | Edge, ya instalado | Edge, Chrome o Chromium | Edge, Chrome o Chromium |
| **Modelo** | Un servicio compatible con OpenAI con su clave, o un servidor de modelos local | Igual | Igual |

## Aviso legal

Mibo es software que usted ejecuta en su propio equipo y se ofrece «tal cual», sin garantía de ningún tipo; los autores no responden de ninguna pérdida derivada de su uso. El servicio de modelos que usted elija recibe lo que Mibo le envía conforme a las condiciones de ese servicio. Los sitios y programas en los que Mibo actúa conservan sus propias condiciones, y sus cuentas siguen siendo responsabilidad suya. Las habilidades, los servidores MCP y los elementos recomendados proceden de terceros; Mibo no los verifica ni los respalda. Esto no es asesoramiento jurídico.

## Licencia

[Apache License 2.0](../../LICENSE). El código de terceros conserva su propia licencia ([NOTICE](../../NOTICE)); los retratos de los personajes están bajo CC BY-NC-SA 4.0 ([detalles](../../mibo/static/characters/LICENSE.md)). Los cambios figuran en el [registro de cambios](../../CHANGELOG.md) (en inglés).
