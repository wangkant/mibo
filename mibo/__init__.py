"""mibo: the `mibo` command (cli.py) opens the local page (app/welcome.py); the character is ``Agent`` (engine/agent.py).

The packages, lowest first; a module imports at its top only from its own package or one before it: store, text,
system, cues, model, config, guards and safety, web, see, skills, shell and desk, recall, feed, connectors, engine,
window, panels, app. Read-only data ships in the package; what the app keeps goes to <home>/runtime/ (store/paths.py)."""

from mibo import consoles

__version__ = "0.5.0"

# Started without a console (pythonw, a packaged shell): what it starts opens no console window.
consoles.hush()
