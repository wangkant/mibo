"""mibo — the application package.

The `mibo` command (cli.py) opens the app's local page (app/welcome.py), which
reaches the character through engine/character.py. The character is ``Agent``
(engine/agent.py): configured by one record (config/settings.py) and composed
from one mixin per concern, in engine/ (the chat, the prompt, the tool loop)
and recall/ (memory).

The packages, lowest first; a module imports at its top only from its own
package or one before it: store/ (the home on disk), text/ (languages and pure
text), system/ (this computer), cues/ (the marks of the character's hands),
model/ (model calls), config/ (what the person set up), guards/ and safety/
(what may happen and who says yes), web/, see/, skills/, shell/ and desk/
(where the character acts), recall/ (memory), feed/ (what it finds),
connectors/ (MCP servers), engine/ (the turn), window/ (the app on the
desktop), panels/ (the page's routes) and app/ (the page put together).

Read-only datasets ship with the package (store/paths.py, seed_file); everything
the app keeps at runtime goes to <home>/runtime/ (store/paths.py, ROOT is the home).
"""

from mibo import consoles

__version__ = "0.5.0"

# Started without a console (pythonw, a packaged shell): what it starts opens no console window.
consoles.hush()
