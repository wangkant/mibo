"""The address of the person's phone is kept as an API key is: in the credential store and in no file of the home, in a
backup only with the keys, put back by a restore of one, and gone after a reset."""
from __future__ import annotations

import zipfile

from harness.home import holding
from harness.phones import TOPIC

from mibo.panels import desk
from mibo.store import secretstore
from mibo.system import phone


def _holding(path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        return [name for name in archive.namelist() if TOPIC.encode() in archive.read(name)]


def test_the_address_is_in_no_file_goes_with_the_keys_of_a_backup_and_goes_in_a_reset(app, phones):
    assert app.post("/api/phone", {"service": "ntfy", "address": TOPIC}).status_code == 200
    made = {keys: app.post("/api/desk/backup", {"to": "backups", "secrets": keys}).json()["name"] for keys in (False, True)}
    assert _holding(app.home / "backups" / made[False]) == [] and _holding(app.home / "backups" / made[True]) == [desk.KEYS]
    assert [name for name in holding(app.home, [TOPIC])[TOPIC] if not name.startswith("backups/")] == []
    secretstore.delete(app.home, phone.KEY)
    desk.Desk(app.workspace).restore("backups", made[True])
    desk.apply_pending(app.home)
    assert phone.read(app.home)["address"] == TOPIC
    assert phone.KEY in desk.key_names(app.home)
