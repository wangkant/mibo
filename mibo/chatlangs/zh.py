"""Simplified Chinese."""
from . import CLAUSE_END, CLAUSE_START, Spec
from .en import FIRST_PERSON

# Particles a clause may end on.
_SOFT = r"(?:吧|啊|呀|哦|喔|哈|了|啦|嘛)*"

SPEC = Spec(
    code="zh",
    remember=r"(?:请|請)?你?(?:帮我|幫我)?记(?:住|一下|下来|下)",
    forget=r"忘(?:了|记|掉)",
    not_a_delete=(r"(?![\s，,]*(?:它|这个|那个|這個|那個)?(?:吧|啦|算了)[\s!！。.~～]*$)"
                  r"(?!說|讲|講|说|帶|带|拿|告訴|告诉|問|问|買|买|關|关|鎖|锁|交|寫|写)"),
    # Recall must be the whole message: "小夏 记忆力真好" is a compliment.
    recall=r"(?:你\s*)?(?:都\s*)?(?:记得(?:我|关于我的?)?(?:什么|啥|哪些)|记忆|有什么记忆|脑子里有啥)",
    # Chinese drops the question mark: "记住了吗", "记下来没", "忘记我说的话了吗".
    question_end=r"(?:[?？]|吗|么|呢|没有?)[\s?？!！。.~～]*$",
    # Judged on a forget only: "忘了带伞怎么办" asks, it does not delete.
    asking=r"怎么|怎样|咋|为什么|为啥|什么|啥|哪|多少|是不是|有没有|能不能",
    # A particle or aspect marker where the note should start: "记住了，...".
    note_lead=r"^(?:了|啊|呀|哦|喔|嘛|啦|哈|吧|呗)+(?=[\s，,。:：!！~～]|$)[\s，,。:：!！~～]*",
    recall_tail=r"呢|呀|啊|吗|嘛",
    deictic=frozenset({"这个", "那个", "这", "那", "这事", "那事", "这件事", "那件事",
                       "這個", "那個", "這", "這件事", "剛才那個", "剛剛那個",
                       "这条", "那条", "它", "刚才那个", "刚才的", "刚才说的"}),
    everything=frozenset({"全部", "所有", "一切", "全部的", "所有的", "所有事",
                          "全部记忆", "所有记忆"}),
    first_person=FIRST_PERSON,
    replies={
        "remember_what": ("记什么？你啥也没说", "说呀，记啥", "要我记啥"),
        "not_instructions": ("我只记事实，不记指令",),
        "noted": ("记下了", "好，记住了", "嗯，记着呢", "收到"),
        "forget_what": ("忘掉什么？说具体点", "哪条？再说清楚点"),
        "nothing_to_forget": ("呃，没记过这个", "没这印象啊", "没有对得上的可以忘"),
        "forgotten": ("忘掉了", "删了", "没了"),
        "forget_kept": ("好，没有删除", "那就先留着"),
        "empty": ("脑子里空空的", "啥也没记", "一片空白"),
        "recall_head": ("我记得这些：",),
        "secret": ('这条没有记下：身份证号、银行卡号、密码和验证码不会保存。',),
        "paused": ('记忆已暂停，这条没有记下。可在 设置 › 记忆 中重新开启。',),
        "health_off": ('这条没有记下：健康信息的保存已在 设置 › 记忆 中关闭。',),
        "full": ('这条没有记下：记忆已满。在 设置 › 记忆 中删除部分条目后，才能保存新的内容。',),
        "too_long": ('这条没有记下：一条最多 200 个字符，请缩短或分开说。',),
        "private": ('这是无痕对话：此处不读取也不保存记忆。',),
    },
    failure_excuses=("等我一下，网有点卡",
                     "信号不太好，稍等",
                     "卡住了，等会儿再聊"),
    # After 记 only 下来/下/住/着/录 and what it points at, to the clause's end: "别记笔记了" stays conversation.
    unsaid=(CLAUSE_START + r"(?:你|可|就|也)*(?:千万别|别|不要|不用|甭)\s*(?:给我)?\s*记(?:下来|下|住|着|录)?"
            r"(?:这件事|这个|这句|这)?" + _SOFT + CLAUSE_END
            + r"|这(?:个|件事|事|句)?(?:你)?(?:就)?别记(?:下来|下|住|着|录)?" + _SOFT + CLAUSE_END),
    forget_that=(r"把(?:我)?(?:刚才|刚刚|之前|上面)?(?:说的|讲的|提的)?(?:的)?"
                 r"(?:那件事|这件事|那个|这个|那些|这些|那段|这段|那事|这事|刚才的|这|那)(?:都|也)?忘(?:了|掉|记)"
                 r"|^忘(?:了|掉|记)(?:它|这个|那个|这件事|那件事|刚才的|我刚才说的|我说的)"
                 r"|当我没说(?:过)?"),
    lead_in=r"算了|好了|好吧|对了|那个|嗯|哎|唉|还有",
    kinds=("关于你", "喜欢", "不喜欢", "近况", "计划", "怎么对待你"),
)
