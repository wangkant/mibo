"""A question a step waits on as the measuring scripts find and answer it in the app's page (safety/cardwait.py): it stands
at the message box (chatask.js), answered by words typed there, or for a very important step by its buttons. Each is an
expression for the page to evaluate."""
from __future__ import annotations

import json

# The newest question that waits and is not yet taken, marked taken on the line the thread keeps of it: its words, what
# it costs and what it is decided on, or "".
TAKE = ("(() => { const q = [...document.querySelectorAll('.line[data-ask]')]"
        ".filter(n => !n.dataset.bench && n.querySelector('.asks')).pop();"
        " if (!q) return ''; q.dataset.bench = '1'; const chat = q.closest('.chat');"
        " return [chat.querySelector('.asklead'), chat.querySelector('.askbody:not([hidden])')]"
        ".filter(Boolean).map(n => n.innerText).join('\\n'); })()")


def answer(yes: bool) -> str:
    """The question that waits answered: by its button when it has two, else “OK” or “no need” typed in the chat box on
    screen and sent. Gives the words pressed or typed."""
    return ("(yes => {"
            " const b = document.querySelector(`.askbody .ask-buttons .pa-btn-${yes ? 'primary' : 'ghost'}`);"
            " if (b) { b.click(); return b.innerText; }"
            " const box = [...document.querySelectorAll('.chat-input')].find(i => i.getClientRects().length);"
            " if (!box) return ''; const words = yes ? '确定' : '不用了'; box.value = words;"
            " box.dispatchEvent(new Event('input')); box.form.requestSubmit(); return words; })"
            f"({json.dumps(yes)})")
