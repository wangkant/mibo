"""Parts of the local page beyond its four first views; each module adds its routes with `mount(app, workspace, body)`.

Every `/api/...` route is already behind the local token and the same-origin check. A `ValueError` whose text is a
code in the module's `ERRORS` becomes a 400 `{"error": code}`; any other code reaches the page as "generic".
"""
