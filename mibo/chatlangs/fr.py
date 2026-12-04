"""French."""
from . import CLAUSE_END, CLAUSE_START, Spec

# Typed apostrophes come straight or curly.
_A = "['’]"

SPEC = Spec(
    code="fr",
    output=(r'''^(?:à partir de maintenant|désormais|dorénavant|toujours|jamais|tu dois|il faut)\b.{0,50}\b(?:répon\w*|parle\w*|écri\w*|termine\w*|finis\w*)\b'''
            r'''|^(?:réponds|termine|finis|parle|écris)\s+(?:toujours|seulement|uniquement|désormais)\b'''),
    # What to say is an order, never a wish about replies.
    instruction=(r'''\b(?:ignore|oublie)\b.{0,40}\b(?:instructions?|règles?|prompt)\b'''
                 r'''|^(?:fais semblant|agis comme|joue le rôle)\b'''
                 r'''|\btu es\b.{0,40}\b(?:humain|humaine|ia|bot|assistant|modèle)\b'''
                 r'''|^(?:à partir de maintenant|désormais|dorénavant|toujours|jamais|tu dois|il faut)\b.{0,50}\b(?:dis|dire)\b'''
                 r'''|^dis\s+(?:toujours|seulement|uniquement|désormais)\b'''),
    reply_verb=r"\brépon\w*",
    manner_about=(r"\b(?:direct\w*|franc|franche|doux|douce\w*|gentil\w*|drôle|humour|blague\w*|sérieu\w*|encourag\w*"
                  rf"|tutoie\w*|vouvoie\w*|messages?|nuit|occupée?)\b|\bappelle-moi\s+\S+|\bne\s+m{_A}appelle\s+pas\s+\S+"),
    reply_about=(r"\b(?:anglais|fran[çc]ais|chinois|espagnol|allemand|japonais|coréen|russe|portugais|italien|bref|brefs"
                 r"|brève|brèves|brièvement|court(?:e|es|s)?|concis(?:e|es)?|long(?:ue|ues|s)?|détaillé(?:e|es|s)?|puces?"
                 r"|listes?|numérot\w*|tableaux?|[ée]mojis?|formel(?:le|les|s)?|poli(?:e|es|s|ment)?|vouvoie\w*"
                 r"|tutoie\w*)\b|\ben\s+détail\b|\b\d+\s+(?:mots|phrases|lignes)\b"),
    reply_words=(rf"\b(?:à\s+partir\s+de\s+maintenant|désormais|dorénavant|toujours|jamais|seulement|uniquement|tu\s+dois"
                 rf"|il\s+faut|s{_A}il\s+(?:te|vous)\s+pla[iî]t|stp|svp|répon\w*|écri\w*|parle\w*|dis|dire|réponses?"
                 rf"|messages?|utilise\w*|me|moi|en|avec|de|des|du|les|la|le|tes|vos|et|ou|ne|pas|plus|moins|sans|très"
                 rf"|sois|soit|merci|que|je|veux|préfère|toutes?|tous|chaque)\b|\b[mlj]{_A}"),
    # Imperatives, tu or vous. "note" is English, "rappelle" alone is "call
    # back", so only the reflexive "rappelle-toi"; "n'oublie pas" only with
    # "que", else it is a reminder to act ("n'oublie pas de manger").
    remember=(r"(?:retiens|retenez|mémorise|mémorisez|souviens[-\s]toi|souvenez[-\s]vous"
              r"|rappelle[-\s]toi|rappelez[-\s]vous"
              r"|gardez?\s+(?:bien\s+)?en\s+(?:tête|tete|mémoire|memoire)"
              rf"|(?:n{_A}\s*)?oubli(?:e|ez)\s+pas(?=\s+qu))(?![\w-])"),
    # "souviens-toi quand on...", "rappelle-toi de la fois où": reminiscing.
    not_a_note=(r"(?![\s,]*(?:bien\s+)?(?:(?:quand(?!\s+même)|comment|quoi|qui|pourquoi"
                r"|où|si|combien|lorsque|la\s+fois|cette\s+fois|le\s+jour|moi|de|du|des)"
                rf"(?![\w-])|d{_A}))"),
    forget=r"(?:oublie|oubliez)(?![\w-])",
    # "oublie ça", "oublie pas de..." (casual "don't forget"), "laisse tomber".
    not_a_delete=(r"(?![\s,]*(?:ça|ca|cela|pas|laisse|c{_A}est\s+pas\s+grave|tout\s+ça)"
                  r"(?![\w-]))").replace("{_A}", _A),
    recall=(rf"(?:qu{_A}est-ce\s+que\s+|que\s+)?(?:tu\s+te|vous\s+vous)\s+"
            r"(?:souviens|rappelles|souvenez|rappelez)\s+de\s+quoi"
            r"|de\s+quoi\s+(?:tu\s+te\s+(?:souviens|rappelles)|te\s+souviens-tu"
            r"|vous\s+vous\s+(?:souvenez|rappelez)|vous\s+souvenez-vous)"
            rf"|qu{_A}(?:est-ce\s+que\s+(?:tu\s+as|t{_A}\s*as|vous\s+avez)|as-tu|avez-vous)"
            r"\s+(?:retenu|en\s+mémoire)"
            rf"|(?:tu\s+as|t{_A}\s*as|vous\s+avez)\s+(?:retenu|quoi)\s+(?:quoi|en\s+mémoire)"
            r"|(?:ta|votre)\s+mémoire\s*\?"),
    recall_tail=r"(?:jusqu{_A}ici|pour\s+l{_A}instant|en\s+fait)".replace("{_A}", _A),
    # The question mark, a tag ("..., non", "hein") or an opening "est-ce que".
    question_end=(r"[?？][\s?？!！.~～]*$|(?:,\s*(?:non|nan|ou\s+pas|ou\s+quoi)|[\s,]hein)[\s!.~]*$"
                  r"|^est-ce\s+qu"),
    asking=(r"(?<![\w-])(?:comment|pourquoi|quoi|combien|où|est-ce|lequel|laquelle)"
            r"(?![\w-])"),
    # "retiens bien que...", "retiens ça : ...", "qu'il..." keeps "il...".
    note_lead=(r"^(?:bien\s+|quand\s+même\s+)?(?:(?:ça|ca|cela|ceci)(?:\s*[:,]\s*|\s*$))?"
               rf"(?:que\s+|qu{_A}\s*)?"),
    query_lead=(r"^(?:(?:tout\s+)?ce\s+que\s+(?:je\s+t{_A}ai|j{_A}ai)\s+dit\s+sur\s+"
                r"|à\s+propos\s+|au\s+sujet\s+|concernant\s+|le\s+truc\s+sur\s+)"
                rf"(?:(?:de|du|des)\s+|d{_A}\s*)?").replace("{_A}", _A),
    deictic=frozenset({"ça", "ca", "cela", "ceci", "ce truc", "ce truc-là", "ça là",
                       "celui-là", "celle-là", "le", "la", "les", "ce que j'ai dit",
                       "tout ça"}),
    everything=frozenset({"tout", "tous", "toutes", "tout le reste", "tout ce que tu sais",
                          "toute ta mémoire", "ta mémoire"}),
    first_person=(r"(?<![\w'’-])(?:je|moi|me|mon|ma|mes|mien|mienne|miens|miennes"
                  r"|moi-même)(?![\w'’-])|(?<![\w'’-])[jm]['’](?=\w)"),
    replies={
        "remember_what": ("retenir quoi ? t'as rien dit", "vas-y, dis",
                          "je retiens quoi lol"),
        "not_instructions": ("je retiens des faits, pas des consignes",),
        "noted": ("noté", "ok, c'est retenu", "retenu"),
        "forget_what": ("oublier quoi ? sois plus précis", "laquelle ? dis-en plus"),
        "nothing_to_forget": ("euh, j'ai jamais noté ça", "ça me dit rien",
                              "rien de tel à oublier"),
        "forgotten": ("oublié", "effacé", "c'est oublié"),
        "forget_kept": ("d'accord, rien d'effacé", "bon, je garde"),
        "empty": ("j'ai la tête vide", "y a rien là-dedans", "j'ai rien retenu pour l'instant"),
        "recall_head": ("Voilà ce dont je me souviens :",),
        "secret": ("Pas gardé : les numéros d'identité et de carte, les mots de passe et les codes ne sont jamais enregistrés.",),
        "paused": ("La mémoire est en pause, donc rien n'a été gardé. Elle se réactive dans Paramètres › Mémoire.",),
        "health_off": ("Pas gardé : l'enregistrement des informations de santé est désactivé dans Paramètres › Mémoire.",),
        "full": ("Pas gardé : la mémoire est pleine. Du nouveau se garde une fois des éléments supprimés dans Paramètres › Mémoire.",),
        "too_long": ("Pas gardé : un élément fait au plus 200 caractères. Raccourcis-le ou coupe-le en deux.",),
        "private": ("Ceci est une discussion temporaire : la mémoire n'y est ni lue ni conservée.",),
    },
    failure_excuses=("attends, ça rame un peu",
                     "deux secondes, la connexion fait des siennes",
                     "réseau bizarre là, laisse-moi une minute"),
    # Frequent in French, rare in English, Spanish, German, Portuguese: so not
    # "que", "de", "le", "tu" (es/pt), "du"/"des" (de), "mais"/"ou" (pt), "on".
    stopwords=frozenset({
        "je", "il", "elle", "ils", "nous", "vous", "est", "suis", "sont", "pas",
        "c'est", "j'ai", "t'es", "ce", "ça", "cette", "avec", "dans", "sur", "qui",
        "au", "aux", "très", "demain", "trop", "aussi", "alors", "quoi", "oui",
        "ouais", "salut", "merci", "vraiment", "encore", "toujours", "rien", "ici",
        "moi", "toi", "peux", "veux", "sais", "fait", "faire", "être", "une",
    }),
    letters="èëîïûùœ",
    unsaid=(CLAUSE_START + r"(?:(?:mais|et|s['’]il te plaît)\s*,?\s*)*(?:ne\s+(?:retiens|note|garde|enregistre|"
            r"mémorise)\s+pas\s+(?:ça|cela)|ne\s+t['’]en\s+souviens\s+pas)(?:,?\s+s['’]il te plaît)?" + CLAUSE_END),
    forget_that=r"oublie (?:ce que je (?:viens de dire|t'ai dit)|ça|cela)\b|fais comme si je n'avais rien dit",
    lead_in=r"bon|bref|ah|enfin",
    kinds=("À propos de toi", "Ce que tu aimes", "Ce que tu n'aimes pas", "Ces temps-ci", "Projets",
           "Comment te parler"),
)
