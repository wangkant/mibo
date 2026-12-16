"""Mibo operating other programs on the computer, for the person, when they ask.

Whether it acts at all is the one acting mode (safety/acting.py). A program is found by
the name the person uses for it, the way Start finds one, and opened from Start
when it is not open (`names`). No program is granted one by one: any program off
the never list (password managers, system and security settings, installers,
shells, banking, other agents, this app; and the person's own Never allow rows)
is used for a task asked for in chat, and only its windows are read or touched
(`grants`). Each program has the tier of its category (full; click for IDEs; view
for web browsers), which the person may lower but never raise. `view` sees a
window as numbered lines (`looking`) and acts through UI Automation (`writing`
for fields), on the building blocks in system/uia.py; `gate` sorts an action into free or
one with an effect outside, which the person confirms in the chat; `strip` is the
border, the strip with Stop and "I'll take over", the stop keys and the pause
when the person uses the window; `hands` puts them together for one task asked
for in chat. Windows only.
"""
