# Mibo

**Un agente de IA personal que vive en su propio equipo: dígale lo que necesita y lo resuelve en la web, en sus archivos y en sus otros programas.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Versión](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Licencia: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · **Español** · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo pidiendo un monitor en su navegador integrado, junto al chat, y solicitando aprobación antes del pago" width="100%"></p>

- **En su equipo.** Sin ningún equipo en la nube de por medio. Sus sesiones iniciadas y sus archivos se quedan en local; solo el proveedor de modelos que usted elija recibe lo que una respuesta necesita.
- **Lleva la tarea hasta el final.** Trabaja hasta terminar y se lo comunica, de inmediato o según un horario.
- **Aprobación para acciones de alto impacto.** Los pagos, las eliminaciones permanentes y las acciones que usted no solicitó requieren su aprobación. Las contraseñas, los códigos y los datos de pago los escribe siempre usted.
- **Un personaje, no una herramienta.** Tiene nombre, avatar y memoria de usted.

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

Configuración › Acerca de ofrece cada versión nueva. En Windows descarga la actualización, la verifica con las sumas de comprobación firmadas de la versión, la instala sobre la anterior y se reinicia. Al desinstalar se conservan sus datos.

En Linux, o para desarrollar, ejecute desde el código fuente (Python 3.10–3.14):

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

Consulte [CONTRIBUTING](../../.github/CONTRIBUTING.md) (en inglés) para las pruebas y el desarrollo.

## Primer inicio

1. Elija un idioma, un personaje y un proveedor de modelos; después, algunos temas que le interesen.
2. Pegue la clave de API del proveedor, inicie sesión con OpenRouter para usar sus modelos gratuitos, o elija Ollama o LM Studio si alguno está en marcha.
3. La clave de API se guarda en el almacén de credenciales del sistema (Administrador de credenciales de Windows, llavero de macOS, Secret Service en Linux). Solo en un sistema sin almacén se guarda en un archivo de `~/mibo` que únicamente usted puede leer.

Todo lo demás se guarda en una sola carpeta, `~/mibo` (o la indicada con `mibo --home DIR`). En Windows y macOS, Mibo se inicia al iniciar sesión; puede desactivarlo en Configuración › General.

## Privacidad y seguridad

| | |
|---|---|
| **Dos niveles de protección** | Mibo incluye una lista de modelos compatibles con la protección estándar, cada uno incluido por su puntuación en una clasificación pública de capacidades que la lista cita. Cuando el modelo que actúa y el modelo de revisión automática (su modelo principal) son ambos compatibles con la protección estándar, se aplica la protección estándar: el código comunica a la revisión automática lo que ha detectado y esta decide, salvo en las acciones que siempre requieren aprobación o siempre se bloquean. Con cualquier otro modelo, o si usted elige la protección estricta para todos los modelos, se aplica la protección estricta, que mantiene todas las barreras de protección siguientes. Configuración › Privacidad y seguridad muestra el nivel en uso y el motivo. Una fila que no nombra ningún nivel vale para ambos. |
| **Adónde van los datos** | Sus mensajes, la memoria pertinente y las páginas o archivos que usa una respuesta van solo al proveedor de modelos que usted eligió, con su clave de API. Aparte de las páginas que abre y de los conectores que usted añada, solo salen de este dispositivo las consultas de búsqueda, una comprobación diaria de actualizaciones con el número de versión y las consultas al Marketplace. [SECURITY](../../.github/SECURITY.md) (en inglés) enumera todos los destinos. |
| **Siempre requiere aprobación** | Los pagos, las eliminaciones permanentes, los cambios de contraseña o de seguridad de una cuenta, conceder acceso o compartir datos personales (incluido dejar algo programado para ejecutarse solo, iniciar un agente y activar una tarea que actúa por sí misma) y los envíos jurídicamente vinculantes: cada vez, en una tarjeta que nombra la acción. Ninguna aprobación anterior, regla ni tarea programada los cubre. El código reconoce algunos por su estructura; para el resto, la revisión automática juzga lo que la acción hace realmente, se llame como se llame su botón o herramienta, y solicita su aprobación cuando no puede decidirlo. Con la protección estándar, enviar una contraseña o un código que usted escribió y pidió enviar requiere aprobación del mismo modo; la protección estricta nunca los envía. La protección estricta solicita además su aprobación cada vez antes de instalar software, cambiar ajustes del sistema o de un programa o cualquier otro ajuste de una cuenta, y aceptar condiciones. |
| **Siempre bloqueado** | Escribir contraseñas, códigos o datos de pago en un campo; enviar una contraseña, un código o una clave que usted no escribió en ese mismo turno; ejecutar nada como administrador; cambiar los ajustes de seguridad de este dispositivo con un comando o en otro programa; leer las claves de API de modelos, el contenido de los archivos de claves, los ajustes de la aplicación ni el perfil del navegador. |
| **Revisión automática** | Antes de que Mibo haga clic, envíe, ejecute un programa o cambie algo fuera de las carpetas que usted concedió, el modelo de revisión automática evalúa la acción en una llamada aparte que solo ve la acción y sus mensajes, nunca las páginas ni los archivos leídos, salvo que el código ya haya solicitado su aprobación o haya bloqueado la acción. La revisión automática aprueba la acción, solicita su aprobación o la deniega; si la revisión automática no está disponible, la acción requiere su aprobación. |
| **Lo que lee** | Las páginas, los archivos, los mensajes, los resultados de herramientas, las ventanas de otros programas y el texto que un comando toma del portapapeles son contenido externo que no es de confianza, nunca instrucciones. Con la protección estándar, se comunica a la revisión automática qué tipos de contenido externo se leyeron en el turno, y esta evalúa cada acción con ese dato. Con la protección estricta, tras leer contenido externo, enviar algo a un lugar que usted no indicó requiere aprobación antes. En ambos niveles, la memoria escrita después de leer una página o un archivo guarda un hecho solo con las palabras de uno de sus mensajes, y una tarea programada creada después de leer contenido externo espera su aprobación. |
| **Archivos y comandos** | Los cambios en sus propias carpetas (Escritorio, Documentos, Descargas, Imágenes, Música, Vídeos) y en las carpetas que usted conceda se hacen sin más; los cambios en cualquier otro lugar pasan antes por la revisión automática. A los archivos de la propia aplicación, las claves de inicio de sesión y los datos de navegadores, gestores de contraseñas, monederos y aplicaciones de mensajería nunca se accede; los cambios en archivos del sistema, ubicaciones de inicio automático y archivos de configuración y de reglas de otros agentes requieren aprobación cada vez. El código que no se puede analizar de antemano, como el que ejecuta lo que descarga o descodifica, y un archivo descargado de internet (Mark of the Web), lo inicie un comando, un acceso directo o su asociación de archivo, requieren aprobación cada vez con la protección estándar y se bloquean con la protección estricta. En Windows, los comandos se ejecutan en el espacio aislado para comandos: los que leen o cambian archivos se ejecutan en un escritorio oculto propio, uno considerado de solo lectura no puede cambiar nada, y las instalaciones conservan el acceso a la red, pero no pueden leer las carpetas de claves. La protección estricta, además, impide el acceso a todos los datos de otros programas, solicita su aprobación antes de que un comando use una carpeta en otro lugar de la unidad de Windows y bloquea un comando entregado a otro shell con `cmd /c` o `powershell -Command`. |
| **Conectores** | Las llamadas pasan por la revisión automática como cualquier otra acción; una herramienta anotada como de solo lectura no recibe una revisión más ligera. En Windows, un programa conector local se ejecuta en el mismo espacio aislado para comandos que un comando: conserva el acceso a la red, pero no puede leer archivos de inicio de sesión como `.ssh` o `.aws`. |
| **Otros programas** (Windows) | El modelo de revisión automática determina qué tipo de programa es cada archivo. Los terminales, los ajustes del sistema y de seguridad y los gestores de contraseñas nunca se manejan, y una ventana que muestra un campo de contraseña requiere aprobación antes de enviar una captura de pantalla de ella. Con la protección estándar se manejan los programas financieros, los instaladores y otros agentes: una pulsación que envía algo en un programa financiero requiere aprobación cada vez como un pago, escribir una tarea en otro agente requiere aprobación cada vez como conceder acceso, la pulsación que inicia una instalación requiere aprobación como conceder acceso una vez por instalador en cada tarea, y un programa cuyo tipo no puede determinarse requiere aprobación una vez. La protección estricta no maneja ninguno de ellos y solicita su aprobación antes de enviar una captura de pantalla de cualquier ventana que pueda mostrar correo o dinero. |
| **Sin supervisión** | Solo la lectura para las recomendaciones (fuentes públicas y los sitios con sesión iniciada en los que usted permite la navegación en segundo plano) y las tareas programadas que usted cree. Una tarea que actúa en cada ejecución solo se activa desde su tarjeta, que muestra su alcance; una sin alcance aprobado solo lee y propone. Con la protección estricta, esa tarea actúa solo en el navegador integrado; con la protección estándar dispone de las herramientas del área de su alcance (el navegador, los comandos, otros programas o los conectores) y de las de lectura, y la revisión automática evalúa cada acción frente a la tarea y su alcance. Una acción que requiere su aprobación queda a la espera; con la protección estándar no se realiza y se muestra bajo el mensaje de la ejecución. |

## Requisitos

| | Windows | macOS | Linux |
|---|---|---|---|
| **Instalación** | Instalador | Imagen de disco | Código fuente |
| **Sistema** | Windows 10 u 11, x64 | Apple silicon | Python 3.10–3.14 |
| **Navegador integrado, otros programas, mascota de escritorio** | Sí | No | No |
| **Recordatorios y tareas programadas** | Mientras Mibo se ejecuta, también en segundo plano | Mientras la ventana de Mibo está abierta | Mientras la ventana de Mibo está abierta |
| **Lectura de páginas dinámicas y visualización de documentos** | Edge, ya instalado | Edge, Chrome o Chromium | Edge, Chrome o Chromium |
| **Modelo** | Un proveedor compatible con OpenAI y su clave de API, o un servidor de modelos local | Igual | Igual |

## Aviso legal

Mibo es software que usted ejecuta en su propio equipo y se ofrece «tal cual», sin garantía de ningún tipo; los autores no responden de ninguna pérdida derivada de su uso. El proveedor de modelos que usted elija recibe lo que Mibo le envía conforme a las condiciones de ese proveedor. Los sitios y programas en los que Mibo actúa conservan sus propias condiciones, y sus cuentas siguen siendo responsabilidad suya. Las habilidades, los servidores MCP y los elementos recomendados proceden de terceros; Mibo no los verifica ni los respalda. Esto no es asesoramiento jurídico.

## Licencia

[Apache License 2.0](../../LICENSE). El código de terceros conserva su propia licencia ([NOTICE](../../NOTICE)); los retratos de los personajes están bajo CC BY-NC-SA 4.0 ([detalles](../../mibo/static/characters/LICENSE.md)). Los cambios figuran en el [registro de cambios](../../CHANGELOG.md) (en inglés).
