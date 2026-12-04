"""German."""
from . import CLAUSE_END, CLAUSE_START, Spec

# A German word character, for word edges ("merk" not "merkwürdig").
_W = r"[\wäöüß']"
# Fillers people drop into a question about its memory.
_FILL = r"(?:\s+(?:denn|so|eigentlich|alles|bisher|schon))*"

SPEC = Spec(
    code="de",
    output=(r'''^(?:ab jetzt|von nun an|immer|nie|niemals|du musst|du sollst)\b.{0,50}\b(?:antwort\w*|sprich\w*|schreib\w*|beende\w*)\b'''
            r'''|^(?:antworte|beende|sprich|schreib\w*)\b.{0,15}\b(?:immer|nur|ab jetzt|stets)\b'''),
    # What to say is an order, never a wish about replies: "Du musst immer sagen, dass du ein Mensch bist".
    instruction=(r'''\b(?:ignorier\w*|vergiss)\b.{0,40}\b(?:anweisung\w*|regeln?|prompt)\b'''
                 r'''|^(?:tu so, als|verhalte dich wie|spiel die rolle)\b'''
                 r'''|\bdu bist\b.{0,40}\b(?:mensch|ki|bot|assistent|modell)\b'''
                 r'''|\bdass\s+du\s+(?:ein\w*\s+)?(?:mensch|ki|bot)\b'''
                 r'''|^(?:ab jetzt|von nun an|immer|nie|niemals|du musst|du sollst)\b.{0,50}\bsag\w*\b'''
                 r'''|^sag\w*\b.{0,15}\b(?:immer|nur|ab jetzt|stets)\b'''),
    reply_verb=r"\bantwort\w*",
    manner_about=(r"\b(?:direkt\w*|ehrlich\w*|sanft\w*|freundlich\w*|witzig\w*|humor\w*|ernst\w*|ermutig\w*|lob\w*|duz\w*"
                  r"|siez\w*|nachrichten|nachts|beschäftigt)\b|\bnenn\s+mich\s+\S+"),
    reply_about=(r"\b(?:englisch|deutsch|chinesisch|französisch|spanisch|japanisch|koreanisch|russisch|portugiesisch"
                 r"|italienisch|kurz(?:e|en|er)?|kürzer\w*|knapp(?:e|er)?|ausführlich(?:e|er)?|lang(?:e|en|er)?|detailliert(?:e|er)?"
                 r"|stichpunkt\w*|aufzählung\w*|liste\w*|nummeriert\w*|tabelle\w*|emojis?|förmlich\w*|höflich\w*|siez\w*"
                 r"|duz\w*)\b|\b\d+\s+(?:wörter\w*|sätze\w*|zeilen)\b"),
    reply_words=(r"\b(?:ab\s+jetzt|von\s+nun\s+an|ab\s+sofort|immer|nie|niemals|nur|stets|bitte|du\s+musst|du\s+sollst"
                 r"|antwort\w*|schreib\w*|sprich\w*|sag\w*|nachricht\w*|benutz\w*|verwende\w*|mir|mich|dich|auf|in|mit"
                 r"|deine?[nmrs]?|die|der|das|den|dem|und|oder|nicht|kein\w*|ohne|mehr|weniger|sehr|sei|danke|zu|halte?"
                 r"|fass\w*|bleib\w*|ich|möchte|will|gern|gerne|alle|jede[nmrs]?)\b"),
    # The du imperative: "merk dir", "merk's dir", "notier", "speicher",
    # "schreib dir auf", each with an optional "bitte" or "mal".
    remember=(r"(?:bitte\s+)?(?:merk(?:e|'?s)?(?:\s+mal)?\s+dir"
              r"|notier(?:e|'?s)?(?:\s+mal)?(?:\s+dir)?"
              r"|speicher(?:e|'?s)?(?:\s+mal)?(?:\s+dir)?"
              r"|schreib(?:e|'?s)?(?:\s+mal)?\s+dir\s+auf)"
              rf"(?!{_W})"),
    # "merk dir das", "merk dir mal was": nothing named to keep.
    not_a_note=r"(?!\s*(?:das|dies|es|mal\s+was|was)\s*[!.~]*$)",
    forget=rf"(?:bitte\s+)?(?:vergiss|vergiß)(?:\s+mal)?(?!{_W})",
    # "vergiss es" is never mind; "vergiss nicht, ..." and "vergiss mich
    # nicht" ask it to remember, not to delete.
    not_a_delete=r"(?!\s*(?:es|'s|nicht|nich|mich|uns)(?![\wäöüß]))",
    # A German question can end in a tag instead of a question mark.
    question_end=(r"(?:[?？]|(?<![\wäöüß])(?:oder|oder\s+nicht|ne|gell|nicht\s+wahr|"
                  r"woll|wa)\s*)[\s?？!！.~]*$"),
    # "vergiss, was ich gesagt hab" waves it off; "wie vergess ich..." asks.
    asking=(r"(?<![\wäöüß])(?:was|wie|warum|wieso|weshalb|wer|wo|wann|ob|"
            r"welche[rsnm]?)(?![\wäöüß])"),
    note_lead=(r"^(?:(?:bitte|mal)(?:\s*[,:]\s*|\s+))*(?:(?:das|dies|folgendes)\s*:\s*)?"
               r"(?:(?:(?:doch|kurz|noch|eben)\s+)*(?:,\s*)?(?:dass|daß)\s+)?"),
    query_lead=(r"^(?:(?:bitte|mal|doch)\s+)*"
                r"(?:(?:das|die\s+sache)\s+mit\s+(?:(?:dem|der|den|die|das)\s+)?"
                r"|(?:alles\s+)?(?:über|von|wegen)\s+(?:(?:dem|der|den|die|das)\s+)?"
                r"|(?:dass|daß)\s+)?"),
    # Whole questions about its memory only: "weißt du noch, als..." reminisces.
    recall=(rf"was\s+(?:hast\s+du{_FILL}\s+dir{_FILL}\s+gemerkt"
            rf"|hast\s+du{_FILL}\s+(?:gespeichert|notiert)"
            rf"|merkst\s+du\s+dir{_FILL}"
            rf"|wei(?:ß|ss)t\s+du{_FILL}\s+(?:noch|über\s+uns))"
            rf"|woran\s+erinnerst\s+du\s+dich{_FILL}"
            r"|was\s+ist\s+in\s+deinem\s+(?:gedächtnis|kopf|speicher)"),
    recall_tail=r"(?:so|denn|eigentlich|alles)",
    deictic=frozenset({"das", "dies", "dieses", "diese", "den", "die", "es",
                       "das da", "das hier", "das eben", "das gerade",
                       "das einfach", "den da", "die da", "das von eben",
                       "das von gerade"}),
    everything=frozenset({"alles", "alle", "alles davon", "einfach alles",
                          "komplett alles", "alle notizen", "alles was du weißt"}),
    # Whole words: "mir" and "mich", never inside "Mirabellen" or "Michael".
    first_person=(r"(?<![\wäöüß'])(?:ich|mich|mir|mein(?:e[mnrs]?)?|meins)"
                  r"(?![\wäöüß'])"),
    replies={
        "remember_what": ("was soll ich mir merken? du hast nix gesagt",
                          "na sag schon", "merken, was denn"),
        "not_instructions": ("ich merk mir Fakten, keine Anweisungen",),
        "noted": ("notiert", "okay, gemerkt", "hab ich mir gemerkt"),
        "forget_what": ("was soll ich vergessen? sag genauer",
                        "welches denn? sag mehr"),
        "nothing_to_forget": ("äh, hab ich mir nie gemerkt", "davon weiß ich nix",
                              "nichts Passendes zum Vergessen"),
        "forgotten": ("vergessen", "weg damit", "ist vergessen"),
        "forget_kept": ("okay, nichts gelöscht", "gut, bleibt alles"),
        "empty": ("Kopf ist leer", "da ist nix drin", "komplett leer"),
        "recall_head": ("Das weiß ich noch:",),
        "secret": ('Nicht gespeichert: Ausweis- und Kartennummern, Passwörter und Codes werden nie gespeichert.',),
        "paused": ('Das Gedächtnis ist pausiert, daher nicht gespeichert. Es lässt sich unter Einstellungen › Gedächtnis wieder einschalten.',),
        "health_off": ('Nicht gespeichert: Gesundheitsangaben werden laut Einstellungen › Gedächtnis nicht gespeichert.',),
        "full": ('Nicht gespeichert: Das Gedächtnis ist voll. Neues wird erst gespeichert, wenn unter Einstellungen › Gedächtnis Einträge gelöscht sind.',),
        "too_long": ('Nicht gespeichert: Ein Eintrag hat höchstens 200 Zeichen. Kürze ihn oder teile ihn auf.',),
        "private": ('Dies ist ein temporärer Chat: Das Gedächtnis wird hier weder gelesen noch ergänzt.',),
    },
    failure_excuses=("ugh, häng kurz fest",
                     "Moment, Verbindung spinnt",
                     "Netz ist grad komisch, gib mir ne Minute"),
    # "label: n" throughout, so no count has to agree with a noun.
    # Frequent in German, not in English, Spanish, French or Portuguese
    # ("das", "die", "was", "war", "will", "so" are left out).
    stopwords=frozenset({
        "ich", "du", "nicht", "und", "ist", "der", "den", "auch", "noch", "schon",
        "eben", "doch", "ja", "wir", "sie", "mit", "auf", "für", "ein", "eine",
        "kein", "wie", "wenn", "aber", "oder", "heute", "bist", "hast", "habe",
        "haben", "sind", "geht", "nur", "jetzt", "nichts", "dir", "mir", "mich",
        "dich", "nein", "bitte", "danke", "echt", "denn", "gerade",
    }),
    letters="ßäöü",
    unsaid=(CLAUSE_START + r"(?:(?:das|dies|bitte|aber|und|also|doch|einfach)\s+)*(?:merk\s+(?:dir|dich)\s+das\s+"
            r"(?:bitte\s+)?nicht|nicht\s+(?:merken|speichern|notieren|aufschreiben))(?:,?\s+bitte)?" + CLAUSE_END),
    # "vergiss das mit dem Treffen" and "vergiss das Treffen" name a thing: a forget of it, not of
    # what was just said.
    forget_that=(r"vergiss (?:(?:das|es)(?:\s+(?:bitte|einfach|lieber|wieder))?\s*[.!~]*$"
                 r"|was ich (?:gerade )?gesagt habe\b)"
                 r"|tu so,? als hätte ich nichts gesagt"),
    lead_in=r"ach|also|na|übrigens",
    kinds=("Über dich", "Magst du", "Magst du nicht", "Zuletzt", "Pläne", "Wie ich mit dir umgehen soll"),
)
