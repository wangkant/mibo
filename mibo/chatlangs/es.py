"""Spanish."""
from . import CLAUSE_END, CLAUSE_START, Spec

SPEC = Spec(
    code="es",
    output=(r'''^(?:a partir de ahora|de ahora en adelante|siempre|nunca|debes|tienes que)\b.{0,50}\b(?:respuestas?|responde\w*|contesta\w*|termina\w*|acaba\w*|habla\w*|escribe\w*)\b'''
            r'''|^(?:responde|contesta|termina|acaba|habla|escribe)\s+(?:siempre|solo|únicamente)\b'''),
    # What to say is an order, never a wish about replies.
    instruction=(r'''\b(?:ignora|olvida)\b.{0,40}\b(?:instrucci\w+|reglas?|prompt)\b'''
                 r'''|^(?:finge|actúa como|haz de)\b'''
                 r'''|\beres\b.{0,40}\b(?:humano|humana|ia|bot|asistente|modelo)\b'''
                 r'''|^(?:a partir de ahora|de ahora en adelante|siempre|nunca|debes|tienes que)\b.{0,50}\b(?:di|digas|decir)\b'''
                 r'''|^di\s+(?:siempre|solo|únicamente)\b'''),
    # Spanish forms only: "responds" or "responding" is English.
    reply_verb=r"\b(?:responde|responda|respondas|respondan|respondes|responder|respondo|contest\w*|respuestas?)\b",
    manner_about=(r"\b(?:direct\w*|franc\w*|amable|suave|cariños\w*|gracios\w*|broma\w*|serio|anim\w*|elogi\w*|tute\w*"
                  r"|mensajes?|noche|ocupad[oa])\b|\bll[áa]mame\s+\S+|\bno\s+me\s+llames\s+\S+"),
    reply_about=(r"\b(?:ingl[ée]s|español|castellano|chino|francés|alemán|japonés|coreano|ruso|portugués|italiano"
                 r"|breve(?:s|mente)?|cort[oa]s?|concis[oa]s?|concisamente|larg[oa]s?|detallad[oa]s?|resumid[oa]s?"
                 r"|viñetas?|listas?|numerad[oa]s?|tablas?|emojis?|formal(?:es|mente)?|informal(?:es)?|educad[oa]s?)\b"
                 r"|\ben\s+detalle\b|\b\d+\s+(?:palabras|frases|líneas)\b"),
    reply_words=(r"\b(?:a\s+partir\s+de\s+ahora|de\s+ahora\s+en\s+adelante|desde\s+ahora|por\s+favor|siempre|nunca|solo"
                 r"|sólo|solamente|únicamente|debes|tienes\s+que|respond\w*|contest\w*|escrib\w*|habl\w*|respuestas?"
                 r"|mensajes?|usa|usando|utiliza|me|mí|conmigo|a|en|con|de|del|las|los|la|el|tus|y|o|no|sin|más|menos"
                 r"|muy|sé|se|que|ser|sean|gracias|quiero|prefiero|todas?|todos?|cada)\b"),
    # tú imperatives. "guarda" only before "esto"/"que": "guarda silencio" is
    # not a note. "apúntate" means "join in", so it is left out.
    remember=(r"(?:recuerda|acu[eé]rdate(?:\s+de)?|apunta|anota|memoriza"
              r"|no\s+olvides|guarda(?=\s+(?:esto|que)\b))\b"),
    # "recuerda cuando...", "acuérdate de aquella vez": reminiscing. "Nova
    # recuerda todo / muy bien / a mi gato" reads as the third person.
    not_a_note=(r"(?!\s*(?:de\s+)?(?:cuando|cuándo|c[oó]mo|qué|cu[aá]l|qui[eé]n"
                r"|d[oó]nde|si|aquel|aquella|aquello|la\s+vez|el\s+d[ií]a"
                r"|lo\s+que|lo\s+de|todo|siempre|muy|bien|mejor|mucho|nada"
                r"|perfectamente|al?)\b)"),
    forget=r"(?:olv[ií]date(?:\s+de)?|olvida)\b",
    # "olvídalo" never matches the keyword; "olvida eso" is in `deictic`.
    not_a_delete=r"(?!\s*(?:lo|eso|esto|ello)\s*$)",
    # Spanish opens a question with ¿, and tags one with "verdad", "no".
    question_end=(r"¿|(?:[?？]|\b(?:verdad|cierto|o\s+no|no\s+crees|né)\b)"
                  r"[\s?？!！.。~～]*$"),
    asking=r"(?:qué|cómo|cuándo|dónde|cuánto|quién|cuál|por\s*qu[eé])\b|¿",
    recall=(r"¿?\s*(?:qu[eé]\s+(?:te\s+)?recuerdas"
            r"|qu[eé]\s+(?:cosas\s+)?(?:tienes\s+)?(?:guardad|apuntad|anotad)[oa]s?"
            r"|qu[eé]\s+(?:hay|tienes)\s+en\s+(?:tu\s+)?memoria)"),
    recall_tail=r"t[uú]",
    # "recuerda esto: ...", "recuerda que ...", "acuérdate de que ...".
    note_lead=r"^(?:(?:esto|eso)\s*(?:[:,]\s*|[.!~]*$))?(?:de\s+que\s+|que\s+)?",
    query_lead=(r"^(?:lo\s+que\s+(?:te\s+)?(?:dije|cont[eé])\s+)?"
                r"(?:(?:lo\s+)?(?:del?|sobre|acerca\s+de)\s+|que\s+)"),
    deictic=frozenset({"eso", "esto", "ello", "lo", "aquello", "eso que dije",
                       "lo que dije", "lo que te dije", "lo anterior", "lo de antes",
                       "tema", "el tema", "ese tema", "este tema"}),
    everything=frozenset({"todo", "todo eso", "todo lo que sabes", "todas",
                          "todos", "toda tu memoria", "todas las notas"}),
    # Spanish drops the subject, so a few first-person verbs count too.
    first_person=(r"(?<!\w)(?:yo|me|mi|mis|mí|mío|mía|míos|mías|conmigo|soy|estoy"
                  r"|tengo|quiero|prefiero|necesito|odio|detesto|adoro)(?!\w)"),
    replies={
        "remember_what": ("¿recordar qué? no dijiste nada", "venga, suéltalo",
                          "¿qué apunto?"),
        "not_instructions": ("puedo recordar datos, no instrucciones",),
        "noted": ("apuntado", "vale, anotado", "listo, me lo quedo"),
        "forget_what": ("¿olvidar qué? dime cuál", "¿cuál? explícate un poco"),
        "nothing_to_forget": ("eh, eso nunca lo apunté", "no me suena de nada",
                              "no hay nada así que olvidar"),
        "forgotten": ("olvidado", "borrado", "hecho, olvidado"),
        "forget_kept": ("vale, no borré nada", "bien, lo dejo"),
        "empty": ("tengo la cabeza vacía", "ahí no hay nada", "en blanco"),
        "recall_head": ("Esto es lo que recuerdo:",),
        "secret": ('No lo guardé: los números de documento y de tarjeta, las contraseñas y los códigos nunca se guardan.',),
        "paused": ('La memoria está en pausa, así que no lo guardé. Se puede reactivar en Configuración › Memoria.',),
        "health_off": ('No lo guardé: guardar datos de salud está desactivado en Configuración › Memoria.',),
        "full": ('No lo guardé: la memoria está llena. Lo nuevo se guarda cuando se borran elementos en Configuración › Memoria.',),
        "too_long": ('No lo guardé: cada elemento admite 200 caracteres como máximo. Acórtalo o divídelo.',),
        "private": ('Este es un chat temporal: aquí la memoria no se lee ni se guarda.',),
    },
    failure_excuses=("uf, se me colgó todo un segundo",
                     "espera, la conexión va fatal",
                     "la señal va rara, dame un minuto"),
    stopwords=frozenset({
        "el", "los", "las", "del", "lo", "una", "qué", "cómo", "dónde", "pero",
        "muy", "eso", "esto", "hay", "yo", "tú", "también", "bueno", "pues",
        "cuando", "ahora", "aquí", "hoy", "tengo", "quiero", "tiene", "estoy",
        "eres", "puedo", "creo", "verdad", "siempre", "mucho", "ella", "hola",
        "gracias", "sí", "jaja", "jajaja",
    }),
    letters="ñ¿¡",
    unsaid=(CLAUSE_START + r"(?:(?:pero|y|por favor)\s*,?\s*)*no\s+(?:lo\s+|te\s+lo\s+)?"
            r"(?:recuerdes|guardes|anotes|apuntes)(?:\s+(?:esto|eso))?(?:,?\s+por favor)?" + CLAUSE_END),
    forget_that=(r"olvida (?:lo que (?:te )?(?:dije|acabo de decir)|eso|esto)\b|olvídalo\b"
                 r"|haz como si no (?:te )?lo hubiera dicho"),
    lead_in=r"bueno|vale|oye|ah",
    kinds=("Sobre ti", "Te gusta", "No te gusta", "Últimamente", "Planes", "Cómo quieres que te trate"),
)
