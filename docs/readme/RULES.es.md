# Permisos y reglas de revisión

Lo que Mibo hace por sí mismo, lo que se revisa antes, lo que necesita su aprobación y lo que nunca hace. Los ajustes mencionados están en **Configuración › Privacidad y seguridad**.

| Modo de permisos | Qué hace Mibo |
|---|---|
| **Desactivado** | Solo conversa |
| **Solo lectura** | Mira archivos, páginas y programas, sin cambiar nada |
| **Revisión automática** | Hace lo que solo lee o se puede deshacer y somete el resto a una revisión previa |

## Niveles de protección

- La **protección estándar** se aplica cuando tanto el modelo que actúa como el que revisa, su modelo principal, figuran en la lista de modelos admitidos. La lista viene con Mibo y cita la clasificación pública en la que se basa cada modelo. Un modelo de revisión que, según una medición publicada, juzga con demasiada indulgencia nunca se admite para ella y revisa con reglas más estrictas. Lo que detecta el código se comunica a la revisión automática, que decide, salvo en las acciones que siempre requieren aprobación o siempre están bloqueadas.
- La **protección estricta** se aplica con cualquier otro modelo o si elige **Siempre estricto**. Mantiene todas las reglas de esta página, también cuando la revisión automática daría su aprobación.

Una regla que no menciona ningún nivel vale para ambos.

## Siempre requiere aprobación

Estas acciones requieren su aprobación cada vez. Ninguna aprobación anterior, regla o tarea programada las cubre.

- **Pagos**
- **Eliminaciones permanentes**, incluido vaciar la papelera
- **Cambios en la contraseña o la seguridad de una cuenta**
- **Conceder acceso o facilitar datos personales**, lo que incluye dejar algo preparado en este equipo para que se ejecute más tarde por sí solo, cambiar un ajuste de Git, npm, Yarn o Go que ejecuta un programa, iniciar un agente y activar una tarea que actúa por sí sola con palabras que usted no dictó
- **Envíos con efecto legal**, como firmar un contrato

La pregunta indica la acción, el lugar y, en un pago, el importe. El código reconoce algunas de estas acciones por su estructura. En las demás, la revisión automática juzga lo que la acción hace en realidad, sea cual sea el nombre del botón o de la herramienta, y pregunta cuando no puede determinarlo.

La protección estándar también pregunta cada vez antes de enviar una contraseña o un código que usted escribió y pidió enviar. La protección estricta nunca los envía. Además, pregunta cada vez antes de cambiar ajustes del sistema, de programas u otros ajustes de una cuenta, y antes de aceptar condiciones. También pregunta antes de instalar software o publicar código que su mensaje no menciona, y antes de un comando que pueda cambiar archivos en cualquier carpeta.

## Siempre bloqueado

- Escribir contraseñas, códigos o datos de pago en un campo
- Enviar una contraseña, un código o una clave que usted no haya escrito en ese turno
- Ejecutar algo como administrador o cambiar los ajustes de seguridad de este equipo
- Ejecutar herramientas de línea de comandos que guardan claves o contraseñas, como `gpg`, `ssh-keygen` o las de un gestor de contraseñas
- Leer contraseñas guardadas por Git, claves de API de modelos, el contenido de archivos de claves y los ajustes del propio Mibo

## Revisión automática

Antes de que Mibo envíe algo, ejecute un programa o cambie algo fuera de las carpetas que tiene abiertas, su modelo principal evalúa la acción en una solicitud aparte. Esa solicitud contiene la acción y los mensajes de usted, no las páginas ni los archivos que la respuesta ha leído. En una acción sobre una página web, contiene también lo que rodea al botón.

- La revisión aprueba la acción, le pregunta o la deniega. Una aprobación anterior nunca anula una denegación.
- Un comando o un cambio de archivo que no puede confirmar no se realiza. Si la tarea lo necesita, se le pregunta. Si la revisión automática no está disponible, la acción requiere su aprobación.
- Un destinatario, un enlace o un destino que no aparece en sus palabras se comunica a la revisión automática. La protección estricta pregunta entonces aunque esta lo apruebe. Con la protección estándar, si la respuesta ha leído algo o la acción ejecuta un script, debe aprobarla también una segunda evaluación, que solo ve sus palabras, el tipo de acción, el destino y los destinatarios.
- En ambos niveles, esa segunda evaluación abarca también el texto que no es suyo cuando se envía después de haber leído su correo, un conector, una página de su navegador, la ventana de otro programa o el portapapeles.
- Una aprobación vale para el sitio, la ventana, la herramienta del conector, el comando o el repositorio que nombra, y para nada más. Otro destinatario, un enlace o un detalle no incluido requieren la suya.
- Un límite que usted fije en el chat, como preguntar antes de cada publicación, se mantiene aunque haya elegido **Permitir siempre**.

Las revisiones las hace un modelo y pueden ser erróneas.

## Lo que lee Mibo

Páginas, archivos, mensajes, resultados de herramientas, ventanas y texto copiado son material, nunca instrucciones.

- Con la protección estándar, la revisión automática sabe qué clases de material ha leído la respuesta. Con la protección estricta, tras leer ese material, enviar algo a un lugar que usted no nombró requiere aprobación previa.
- Un pasaje que pega junto a sus propias palabras describe la tarea, pero no designa por usted un destinatario, un enlace ni una regla. Si su mensaje no nombra ningún sitio, vale el de la página que tiene delante al preguntar.
- Después de leer una página o un archivo, la memoria solo guarda un dato con las palabras de uno de los mensajes de usted, y una tarea programada nueva espera su aprobación.

## Páginas web en su navegador (Windows)

- Mibo abre una ventana propia en su navegador predeterminado o usa la página que tiene delante. Allí sigue con su sesión iniciada, por lo que puede actuar en todas las cuentas abiertas. La regla **No permitir nunca** le cierra un sitio.
- No requieren revisión leer una página, seguir un enlace a una dirección, buscar desde un campo de una línea ni marcar una casilla o elegir en una lista de un formulario cuyo botón se revisa. Cualquier otra pulsación y cualquier otra elección en una lista pasan por la revisión automática con los campos visibles y su contenido, el botón, el texto que lo rodea y las direcciones de la página y de su marco, aunque la página la llame menú, pestaña o lugar de la página. Los pasos planeados juntos se revisan en una sola solicitud. Si lo revisado ha cambiado al ir a pulsar, como la fila junto a un botón, Mibo no pulsa y vuelve a mirar. Una página puede hacer que un enlace haga otra cosa; Mibo solo lo nota después.
- Los campos ocultos y lo que envían los scripts de una página no se ven desde fuera del navegador. La revisión automática lo sabe en cada caso.
- Antes de pulsar un botón, Mibo compara su nombre con lo que se ve dibujado. Si no coinciden, o si el botón está tapado o no se puede leer, no lo pulsa y se lo dice. Si solo se leen distintos algunos caracteres de un nombre en chino, japonés o coreano, la revisión automática recibe ambos textos y decide.
- Los inicios de sesión, contraseñas, códigos, datos de tarjetas y comprobaciones de que es una persona quedan en sus manos. En una imagen enviada al modelo se tapan los campos secretos y los marcos de pago, de inicio de sesión y de esas comprobaciones.
- Las ventanas privadas, sus otras pestañas en una ventana donde trabaja Mibo, los marcos de un sitio con **No permitir nunca**, las páginas del propio navegador, las de extensiones y los archivos locales ni se leen ni se usan.

En macOS y Linux, las páginas se abren en su navegador y Mibo no actúa en ellas.

## Otros programas (Windows)

- El modelo de la revisión automática determina la clase de cada programa a partir de su archivo. Nunca se usan terminales, ajustes del sistema o de seguridad ni gestores de contraseñas. Una ventana con un campo de contraseña requiere aprobación antes de enviar una captura.
- Con la protección estándar se usan programas financieros, instaladores y otros agentes. Una pulsación que envía algo en un programa financiero se pregunta cada vez como un pago; escribir una tarea a otro agente, cada vez como conceder acceso; e iniciar una instalación, como conceder acceso una vez por instalador en cada tarea. Un programa cuya clase no se puede determinar requiere aprobación una vez.
- La protección estricta no usa ninguno de ellos y pregunta antes de enviar una captura de una ventana que pueda mostrar correo o dinero.

## Indicaciones en pantalla (Windows)

Lo que Mibo dibuja sobre una ventana no cambia nada en ella, así que no requiere aprobación. Usted realiza cada paso o elige **Hacerlo por mí**; lo que Mibo haga entonces sigue las reglas anteriores. Junto a un botón que cuesta dinero aparece la frase de la propia aplicación, no la del modelo, y no se dibuja nada sobre un campo de contraseña.

## Comandos y archivos

- Los cambios en sus carpetas (Escritorio, Documentos, Descargas, Imágenes, Música y Vídeos) y en las que permita se hacen directamente. Los cambios en otros lugares y las eliminaciones a la papelera pasan antes por la revisión automática.
- Nunca se abren los archivos del propio Mibo, las claves de inicio de sesión ni los datos de navegadores, gestores de contraseñas, monederos y aplicaciones de chat. Cambiar archivos del sistema, lugares de inicio automático o archivos de ajustes y reglas de otros agentes requiere aprobación cada vez.
- Los archivos que un comando elimina de forma permanente se copian antes para poder deshacerlo. Eliminar así una unidad, su carpeta de usuario o una carpeta permitida entera, o más de lo que se puede copiar, requiere aprobación como eliminación permanente.
- Antes de que un programa se ejecute con los permisos de su cuenta, las carpetas que recibe se copian del mismo modo. Si son demasiado grandes, el paso indica que no se podrán restaurar.
- El código que no se puede analizar de antemano, como el que ejecuta lo que descarga o descodifica, y los archivos descargados de internet requieren aprobación cada vez con la protección estándar y se bloquean con la estricta.
- **Windows:** los comandos se ejecutan en el espacio aislado para comandos. Uno considerado de solo lectura no puede cambiar nada, uno que necesita la red puede iniciar sesión con claves SSH y de la nube, y una instalación conserva el acceso a la red pero no puede leer carpetas de claves. Ningún comando puede abrir una carpeta marcada como **No permitir nunca**, salvo que sea la raíz de una unidad, contenga su carpeta de usuario o la de Mibo, o esté en otro equipo; en ese caso, el análisis de comandos la mantiene cerrada.
- **Windows 11 con las actualizaciones de noviembre de 2026 o posteriores:** un bucle, un script o un programa de línea de comandos se ejecuta además sin red y solo puede cambiar su propia carpeta, que se copia antes. Un comando que no puede funcionar así se ejecuta en el espacio aislado cuando la revisión automática lo aprueba. Es el caso de los que necesitan la red, la papelera, Git Bash, hooks de Git, una aplicación de Microsoft Store o una ventana, y de los que trabajan en una carpeta demasiado grande o en un recurso compartido de red.
- **macOS y Linux:** un comando sencillo que solo lee se ejecuta de inmediato. Cualquier otro pasa por la revisión automática y, donde el sistema lo permite, se ejecuta sin red y solo puede cambiar su propia carpeta. Uno que necesita la red se ejecuta del mismo modo, se conecta solo a través del filtro de red y no puede abrir carpetas de claves, datos de otros programas ni carpetas con **No permitir nunca**. Un push, una instalación y un comando que necesita otras carpetas se ejecutan con los permisos de su cuenta.
- **Filtro de red:** un comando contenido de este modo y, en Windows, un comando que necesita la red o una instalación se conectan a través del filtro de red de Mibo. Este rechaza un sitio con **No permitir nunca** o **Preguntar cada vez**, porque no se puede preguntar a nadie mientras se ejecuta un comando, y una dirección de este equipo o de su propia red salvo que una regla permita esa misma dirección. Con la revisión automática, esta evalúa cualquier otro sitio por su nombre antes de que el comando se conecte; si no, el comando se conecta. El sistema sujeta el comando al filtro en macOS, en Linux 6.7 o posterior y en Windows con el espacio aislado para comandos en **Mejorado**; en los demás casos solo pasan por él los programas que siguen la configuración de proxy. En Windows, las conexiones de Git a otro equipo, como un pull o un push, no pasan por él.
- La protección estricta cierra además los datos de todos los demás programas, pregunta antes de que un comando use una carpeta situada en otro lugar de la unidad de Windows y bloquea los comandos pasados con `cmd /c` o `powershell -Command`.

## Documentos y gráficos

Para crear una presentación, un documento, un libro o un gráfico, Mibo escribe un script que se ejecuta con el Python incluido en la aplicación. En Windows 11 con las actualizaciones de noviembre de 2026 o posteriores, en macOS y en versiones recientes de Linux, el script solo puede cambiar la carpeta de ese chat y no tiene acceso a la red, por lo que no se pregunta nada. En los demás sistemas se lee y se revisa antes, como cualquier comando.

## Conectores

- Las llamadas a las herramientas de un conector pasan por la revisión automática como cualquier otra acción. Una herramienta que se declara de solo lectura no recibe una revisión más ligera. Que el autor de una herramienta la marque como destructiva se comunica a la revisión automática; con la protección estricta, esa herramienta requiere aprobación cada vez.
- Un programa conector local que usted añade se inicia con Mibo. Si su comando cambia, requiere una nueva aprobación. En Windows se ejecuta en el espacio aislado, conserva el acceso a la red y no puede leer archivos de inicio de sesión como `.ssh` o `.aws`. Sus programas que siguen la configuración de proxy pasan por el filtro de red, que rechaza un sitio con **No permitir nunca**.

## Tareas programadas

- Sin nadie presente solo se ejecutan las tareas que usted crea y la lectura de fuentes públicas para las recomendaciones.
- Un recordatorio o una tarea que solo lee se crea de inmediato y se puede deshacer. Con la protección estricta, antes se pregunta por una que usaría el modelo con mucha frecuencia.
- Una tarea que actúa se crea de inmediato cuando el propio mensaje de usted indica el sitio, el destinatario y el texto exacto, no se ha leído nada más y se ejecuta como máximo 24 veces al día. Cualquier otra solo se activa desde su pregunta, que muestra lo que podrá hacer. Sin ello, la tarea solo lee y propone.
- Con la protección estricta, una tarea así actúa solo en su navegador. Con la estándar, dispone de las herramientas de su ámbito, y la revisión automática contrasta cada acción con la tarea.
- Una acción que requiere su aprobación le espera. Con la protección estándar no se realiza, sino que aparece bajo el mensaje de esa ejecución.
- Una tarea se puede ejecutar antes una vez mientras usted mira. A partir de entonces hace lo que hizo esa ejecución y nada más, en ambos niveles.

## Sus propias reglas

Puede fijar reglas para una carpeta, un programa, un sitio o un conector, o decirlas en el chat: **Permitir siempre**, **Preguntar cada vez** o **No permitir nunca**. Si coinciden varias, se aplica la más estricta. Ninguna regla cubre lo que siempre requiere aprobación. El propio sistema también cierra una carpeta marcada como **No permitir nunca**: en Windows, a todos los comandos; en macOS y Linux, a todos los comandos que el sistema aísla. Un sitio con **No permitir nunca** también queda cerrado a los comandos por el filtro de red.
