"""What the person sees of the character's hands while it works: a pointer that glides to where it clicks, a
ripple on the click, a soft outline round the control in use, an ink line under a field as it types and a band of
light across what it reads. One design for the page in the app's browser and for other programs, in the colours of
the README's top picture (tools/readme_hero.py).

Drawn in small windows of the app's own laid over the screen (`layer`), never in the page or the program: nothing
of it is in a page's document, in a page's or a window's picture, or in the way of a click. Only for the person
watching: an action never waits for it, and every mark goes by itself within a few seconds.

- `plan` says what is on screen at each moment (pure, the same on every system);
- `paint` draws each mark (GDI+);
- `layer` shows them (Win32). The browser pane and operating other programs exist on Windows only.
"""
