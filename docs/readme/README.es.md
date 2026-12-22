# Mibo

**Un agente de IA personal que se ejecuta en su equipo. Dígale qué necesita y él hace el trabajo: en sus archivos, en la web y, en Windows, también en sus otros programas. Los pagos y las eliminaciones permanentes esperan siempre su aprobación.**

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="La ventana de Mibo, con la interfaz en inglés: un chat junto a la página de pedido de una tienda, abierta en el navegador integrado. Mibo ha rellenado el pedido de un monitor; una tarjeta del chat advierte «Esto realiza un pago y no se puede deshacer» y ofrece «Pagar $279.00» y «Cancelar»." width="100%"></picture><br><sub>Mibo en Windows, a la espera de aprobación antes de un pago. La tienda es un ejemplo.</sub></p>

<p align="center"><b><a href="https://github.com/wangkant/mibo/releases/latest">Descargar para Windows</a></b> · <b><a href="https://github.com/wangkant/mibo/releases/latest">Descargar para macOS</a></b> · <a href="#ejecutar-desde-el-código-fuente">Ejecutar desde el código fuente en Linux</a></p>

<p align="center">Gratuito y de código abierto. No requiere cuenta de Mibo. El modelo de IA lo elige usted: uno gratuito, uno para el que tenga una clave de API o uno que se ejecute en su equipo.</p>

<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <b>Español</b> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.pt-BR.md">Português (Brasil)</a> · <a href="README.ru.md">Русский</a></sub></p>

## Qué puede pedirle

- **«Compra en shop.example el monitor 4K de 27 pulgadas más barato que tenga USB-C»**<br>
  Mibo recorre las páginas de la tienda en su navegador integrado, junto al chat, y usa la cuenta con la que usted inició sesión en ella. El pago espera su aprobación. Si el sitio exige una verificación humana, Mibo le cede la página. *Windows*
- **«Organiza mi carpeta Descargas por tipo de archivo»**<br>
  Los archivos se reparten en carpetas, la respuesta enumera todos los cambios y basta un clic para deshacerlos. *Windows, macOS, Linux*
- **«Cada mañana a las 8, resúmeme las últimas noticias»**<br>
  La tarea queda creada y muestra su próxima ejecución. El resumen llega al chat, con enlaces. *Windows, macOS, Linux, [mientras Mibo se ejecuta](#requisitos)*
- **«Busca las principales noticias de tecnología de hoy y enlaza las fuentes»**<br>
  Mibo busca en la web y responde con enlaces. No hace falta cuenta en ningún buscador. *Windows, macOS, Linux*

Las tres primeras necesitan un modelo que admita la llamada a herramientas. Mibo lo comprueba en cuanto se conecta un modelo y muestra el resultado en Configuración › Modelo.

<p align="center"><img src="files-en.webp" alt="Interfaz en inglés, tras pedir «Organiza mi carpeta Descargas por tipo de archivo»: once archivos movidos a Documentos, Imágenes y Música, enumerados uno a uno, con el botón «Deshacer estos cambios»" width="410" align="top"> <img src="schedule-en.webp" alt="Interfaz en inglés, tras pedir «Cada mañana a las 8, resúmeme las últimas noticias»: la tarea ya creada, con su próxima ejecución y «Deshacer», y el primer resumen a la mañana siguiente, con enlaces a las fuentes" width="410" align="top"></p>

## Usted mantiene el control

- **Pregunta antes de lo irreversible**<br>
  Los pagos, las eliminaciones permanentes, los cambios de contraseña o de seguridad de una cuenta, la concesión de acceso o el uso compartido de datos personales y los envíos jurídicamente vinculantes requieren su aprobación cada vez. Ninguna aprobación anterior los cubre.
- **Los datos secretos los escribe usted**<br>
  Mibo nunca introduce contraseñas, códigos ni datos de pago. Cuando hacen falta, le deja la página a usted.
- **Las acciones se revisan antes de realizarse**<br>
  Lo que solo lee o se puede deshacer se ejecuta directamente. Todo lo demás se evalúa antes en una llamada aparte a su modelo principal, en la que este nunca ve las páginas ni los archivos leídos. Si esa revisión no está disponible, la acción requiere su aprobación.
- **Sin servidores de Mibo de por medio**<br>
  Los chats, los archivos y las sesiones iniciadas se guardan en su equipo. El proveedor de modelos que usted elija recibe lo necesario para cada respuesta; con un modelo en su propio equipo, eso tampoco sale de él.
- **Los cambios en los archivos se pueden deshacer**<br>
  Durante un máximo de 30 días, un clic revierte lo que una respuesta cambió en sus archivos. Los que se hayan modificado después se quedan como están, y algunos, como un archivo editado de más de 20 MB, no se pueden recuperar; en ese caso, Mibo indica cuántos.

[Todas las reglas en detalle](#privacidad-y-seguridad)

## Instalación

- **Windows 10 u 11 (x64)**: `mibo-<versión>-setup.exe`, en la [última versión](https://github.com/wangkant/mibo/releases/latest)<br>
  Se instala para su cuenta, sin permisos de administrador. El instalador no tiene firma de código: si SmartScreen lo detiene, elija **Más información** y después **Ejecutar de todas formas**.
- **macOS (chip de Apple)**: `mibo-<versión>-macos-arm64.dmg`, en la [última versión](https://github.com/wangkant/mibo/releases/latest)<br>
  Arrastre `mibo.app` a Aplicaciones. La aplicación no está notarizada: la primera vez que la abra, elija **Abrir igualmente** en Ajustes del Sistema › Privacidad y seguridad.

Después, conecte un modelo y escriba lo que necesita. Hay tres formas de conectarlo:

- **Iniciar sesión con OpenRouter** y usar sus modelos gratuitos: 50 solicitudes al día hasta que haya comprado 10 créditos. Una tarea puede utilizar varias solicitudes, y algunos proveedores gratuitos conservan los datos que reciben.
- **Pegar una clave de API** de un proveedor de la lista o de cualquier otro compatible con OpenAI. OpenRouter, Google Gemini, Groq y Zhipu tienen un nivel gratuito.
- **Usar Ollama o LM Studio**, si alguno se está ejecutando en su equipo. No hacen falta ni cuenta ni clave de API.

Las claves de API se guardan en el almacén de credenciales del sistema (el Administrador de credenciales de Windows, el llavero de macOS, Secret Service en Linux). Solo si el sistema no dispone de uno se guardan en un archivo que únicamente usted puede leer. Todo lo demás permanece en una sola carpeta, `~/mibo` (o la que indique con `mibo --home DIR`), que se conserva al desinstalar.

En Windows y macOS, Mibo se abre cuando usted inicia sesión en el equipo; puede desactivarlo en Configuración › General. Las nuevas versiones se ofrecen en Configuración › Acerca de. En Windows, Mibo descarga la actualización, la verifica con las sumas de comprobación firmadas de la versión, la instala sobre la anterior y se reinicia; en macOS, abre la imagen de disco ya verificada para que usted la instale.

### Ejecutar desde el código fuente

En Linux o macOS, con Python 3.10–3.14:

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

En Debian y Ubuntu, instale antes lo que necesita la ventana:

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Si se inicia desde un repositorio clonado, Mibo guarda sus datos en la carpeta de ese repositorio, salvo que indique `--home DIR`. Para las pruebas y el desarrollo, consulte [CONTRIBUTING](../../.github/CONTRIBUTING.md) (en inglés).

## Todo lo que hace

| | | Sistemas |
|---|---|---|
| **Navegador integrado** | Pestañas junto al chat. Mibo hace clic, escribe y sube archivos en las páginas mientras usted lo observa; puede usted tomar el control en cualquier momento. | Windows |
| **Otros programas** | Maneja las ventanas de otros programas mediante UI Automation. | Windows |
| **Archivos** | Busca, lee, escribe y mueve archivos en sus carpetas. | Todos |
| **Comandos** | Ejecuta comandos de PowerShell en un espacio aislado. | Windows |
| **Web** | Lee páginas y busca en la web, sin necesidad de una clave de API de búsqueda. | Todos |
| **Tareas programadas** | Recordatorios, tareas y comprobaciones que se ejecutan según un horario e informan en el chat. | Todos |
| **Agentes** | Agentes propios, con instrucciones permanentes y sus propios chats. | Todos |
| **Habilidades y MCP** | Habilidades `SKILL.md` y servidores MCP de catálogos seleccionados (Marketplace). Las habilidades que ejecutan un script o un comando funcionan solo en Windows. | Todos |
| **Recomendaciones** | De una en una, cuando usted las pide, y con el motivo. | Todos |
| **Memoria** | Datos sobre usted y sus planes, con fecha; se modifican o eliminan cuando usted lo pide. | Todos |
| **Su modelo** | Cualquier proveedor compatible con OpenAI, o bien Ollama y LM Studio. | Todos |
| **Diez idiomas** | En toda la interfaz. | Todos |

Un modelo sin llamada a herramientas puede conversar y responder a partir de búsquedas web. Los archivos, los comandos, el uso del navegador, el uso del equipo y las tareas programadas sí la necesitan.

## Personajes

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="characters-still.webp"><img src="characters.webp" alt="Mibo, Dragona Blanca, Pez Gordo y Señorita" width="100%"></picture></p>

<p align="center">Mibo · Dragona Blanca · Pez Gordo · Señorita</p>

Su agente tiene un nombre, un rostro y una manera de hablar. Elija uno de los cuatro personajes o cree el suyo. En Windows también puede aparecer en el escritorio: Configuración › General › Mostrar la mascota de escritorio.

## Privacidad y seguridad

Sus mensajes, la memoria pertinente y las páginas o los archivos que usa una respuesta se envían solo al proveedor de modelos que usted eligió, con su clave de API. Aparte de las páginas que abre y de los conectores que usted añade, de este dispositivo solo salen las consultas de búsqueda, una comprobación diaria de actualizaciones que incluye el número de versión y las consultas al Marketplace. [SECURITY](../../.github/SECURITY.md) (en inglés) enumera todos los destinos.

<details>
<summary><b>Todas las reglas en detalle</b></summary>

| | |
|---|---|
| **Dos niveles de protección** | Mibo incluye una lista de modelos compatibles con la protección estándar, cada uno incluido por su puntuación en una clasificación pública de capacidades que la propia lista cita. Cuando tanto el modelo que actúa como el de revisión automática (su modelo principal) son compatibles con la protección estándar, se aplica esta: el código comunica lo que detecta a la revisión automática, que toma la decisión, salvo en las acciones que siempre requieren aprobación o siempre se bloquean. Con cualquier otro modelo, o si usted elige la protección estricta para todos los modelos, se aplica la protección estricta, que mantiene todas las barreras de protección descritas a continuación. Configuración › Privacidad y seguridad muestra el nivel en uso y el motivo. Las filas que no mencionan ningún nivel valen para ambos. |
| **Siempre requiere aprobación** | Los pagos, las eliminaciones permanentes, los cambios de contraseña o de seguridad de una cuenta, la concesión de acceso o el uso compartido de datos personales (lo que incluye configurar algo en este equipo para que más adelante se ejecute por sí solo, iniciar un agente y activar una tarea que actúa por sí sola) y los envíos jurídicamente vinculantes: cada vez, en una tarjeta que indica la acción. Ninguna aprobación anterior, regla ni tarea programada los cubre. El código reconoce algunos por su estructura; en el resto, la revisión automática juzga lo que la acción hace en realidad, sea cual sea el nombre del botón o de la herramienta, y requiere su aprobación cuando no puede determinarlo. Con la protección estándar, enviar una contraseña o un código que usted escribió y pidió enviar requiere aprobación del mismo modo; la protección estricta nunca los envía. La protección estricta requiere además aprobación cada vez antes de instalar software, de cambiar la configuración del sistema o de un programa, o cualquier otro ajuste de una cuenta, y de aceptar condiciones. |
| **Siempre bloqueado** | Escribir contraseñas, códigos o datos de pago en un campo; enviar una contraseña, un código o una clave que usted no haya escrito en ese mismo turno; ejecutar cualquier cosa como administrador; cambiar la configuración de seguridad de este dispositivo con un comando o en otro programa; leer las claves de API de los modelos, el contenido de los archivos de claves, la configuración de la aplicación o el perfil del navegador. |
| **Revisión automática** | Las acciones que solo leen o se pueden deshacer se ejecutan directamente. Antes de que Mibo envíe algo, ejecute un programa o cambie algo fuera de las carpetas a las que usted dio acceso, el modelo de revisión automática evalúa la acción en una llamada aparte que solo ve la acción y los mensajes que usted escribió, nunca las páginas ni los archivos leídos, salvo que el código ya haya requerido su aprobación o bloqueado la acción. La revisión automática aprueba la acción, requiere su aprobación o la deniega; si no está disponible, la acción requiere su aprobación. |
| **Lo que lee** | Las páginas, los archivos, los mensajes, los resultados de las herramientas, las ventanas de otros programas y el texto que un comando toma del portapapeles son contenido externo que no es de confianza, nunca instrucciones. Con la protección estándar, se informa a la revisión automática de qué tipos de contenido externo se han leído en el turno, y esta evalúa cada acción teniéndolo en cuenta. Con la protección estricta, después de leer contenido externo, enviar cualquier cosa a un lugar que usted no haya indicado requiere aprobación previa. En ambos niveles, la memoria escrita después de leer una página o un archivo solo conserva un dato con las palabras de uno de los mensajes que usted escribió, y una tarea programada creada después de leer contenido externo espera su aprobación. |
| **Comandos y archivos** | Los cambios en sus propias carpetas (Escritorio, Documentos, Descargas, Imágenes, Música y Vídeos) y en aquellas a las que usted dé acceso se realizan directamente; los cambios en cualquier otro lugar y las eliminaciones que van a la papelera pasan antes por la revisión automática. Nunca se accede a los archivos de la propia aplicación, a las claves de inicio de sesión ni a los datos de navegadores, gestores de contraseñas, monederos y aplicaciones de chat; los cambios en archivos del sistema, en ubicaciones de inicio automático y en los archivos de configuración y de reglas de otros agentes requieren aprobación cada vez. El código que no se puede analizar de antemano, como el que ejecuta lo que descarga o descodifica, y los archivos descargados de internet (Mark of the Web), ya los inicie un comando, un acceso directo o su asociación de archivo, requieren aprobación cada vez con la protección estándar y se bloquean con la protección estricta. Los comandos se ejecutan solo en Windows, en el espacio aislado para comandos: los que leen o cambian archivos se ejecutan en un escritorio oculto propio, los que se evalúan como de solo lectura no pueden cambiar nada, y las instalaciones conservan el acceso a la red, pero no pueden leer las carpetas de claves. La protección estricta impide además el acceso a los datos de todos los demás programas, requiere aprobación antes de que un comando use una carpeta situada en otro lugar de la unidad de Windows y bloquea los comandos que se pasan a otro shell con `cmd /c` o `powershell -Command`. |
| **Conectores** | Las llamadas pasan por la revisión automática como cualquier otra acción; que una herramienta esté anotada como de solo lectura no hace menos rigurosa su revisión. En Windows, un programa conector local se ejecuta en el mismo espacio aislado que los comandos: conserva el acceso a la red, pero no puede leer archivos de inicio de sesión como `.ssh` o `.aws`. |
| **Otros programas** (Windows) | El modelo de revisión automática determina, a partir del archivo de cada programa, de qué tipo de programa se trata. Los terminales, la configuración del sistema y de seguridad y los gestores de contraseñas no se manejan nunca, y si una ventana muestra un campo de contraseña, enviar una captura de pantalla de ella requiere aprobación previa. Con la protección estándar sí se manejan los programas financieros, los instaladores y otros agentes: una pulsación que envía algo en un programa financiero requiere aprobación cada vez, como un pago; escribir una tarea en otro agente requiere aprobación cada vez, como una concesión de acceso; la pulsación que inicia una instalación requiere aprobación, como una concesión de acceso, una vez por instalador en cada tarea; y un programa cuyo tipo no se puede determinar requiere aprobación una vez. La protección estricta no maneja ninguno de ellos y requiere aprobación antes de enviar una captura de pantalla de cualquier ventana que pueda mostrar correo o dinero. |
| **Sin supervisión** | Solo la lectura para las recomendaciones (fuentes públicas y los sitios con sesión iniciada en los que usted permita la navegación en segundo plano) y las tareas programadas que usted cree. Los recordatorios y las tareas de solo lectura que pida se crean al momento y se pueden deshacer; con la protección estricta, si fueran a ejecutarse con mucha frecuencia, se le consulta antes. Una tarea que actúa en cada ejecución solo se activa desde su tarjeta, que muestra su alcance; una tarea sin un alcance aprobado solo lee y propone. Con la protección estricta, las tareas que actúan lo hacen únicamente en el navegador integrado; con la protección estándar, disponen de las herramientas del área a la que corresponde su alcance (el navegador, los comandos, otros programas o los conectores) y de las de lectura, y la revisión automática evalúa cada acción con arreglo a la tarea y a su alcance. Una acción que requiere su aprobación queda a la espera de que usted decida; con la protección estándar, en lugar de realizarse, figura bajo el mensaje de esa ejecución. |

</details>

## Requisitos

| | Windows | macOS | Linux |
|---|---|---|---|
| **Instalación** | Instalador | Imagen de disco | Desde el código fuente |
| **Sistema** | Windows 10 u 11, x64 | Chip de Apple | Python 3.10–3.14 |
| **Navegador integrado, comandos, otros programas, mascota de escritorio** | Sí | No | No |
| **Recordatorios y tareas programadas** | Mientras Mibo se ejecuta, también en segundo plano | Mientras la ventana de Mibo está abierta | Mientras la ventana de Mibo está abierta |
| **Lectura de páginas dinámicas y visualización de documentos** | Edge (preinstalado) | Edge, Chrome o Chromium | Edge, Chrome o Chromium |
| **Modelo** | Un inicio de sesión con OpenRouter, la clave de API de un proveedor compatible con OpenAI o un servidor de modelos local | Igual | Igual |

## Exención de responsabilidad

Mibo es software que usted ejecuta en su propio equipo y se ofrece «tal cual», sin garantía de ningún tipo; los autores no responden de ninguna pérdida derivada de su uso. El proveedor de modelos que usted elija recibe lo que Mibo le envía conforme a las condiciones de ese proveedor. Los sitios y programas en los que actúa Mibo mantienen sus propias condiciones, y usted sigue siendo responsable de sus cuentas. Las habilidades, los servidores MCP y los elementos recomendados proceden de terceros; Mibo no los verifica ni los respalda. Este texto no constituye asesoramiento jurídico.

## Licencia

[Apache License 2.0](../../LICENSE). El código de terceros conserva su propia licencia ([NOTICE](../../NOTICE)); los retratos de los personajes se publican bajo CC BY-NC-SA 4.0 ([detalles](../../mibo/static/characters/LICENSE.md)). Los cambios figuran en el [registro de cambios](../../CHANGELOG.md) (en inglés).

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![Versión](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![Licencia: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)
