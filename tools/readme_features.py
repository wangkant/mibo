"""Draw the README's feature overview, one SVG per README language, into docs/readme/features-<code>.svg.

    python tools/readme_features.py [--only en,zh-CN]

Three columns of four cards, each an icon, a name and one line. The words are below; a language without them is
skipped. Text is laid out here (SVG does not wrap): a line's width is estimated from its characters, and a card
whose text would run past two lines fails the run, so the words are shortened rather than the art.
"""
from __future__ import annotations

import argparse
import sys
import unicodedata
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "readme"

W, PAD, TOP, GAP_X, GAP_Y = 1200, 40, 34, 20, 16
COL = (W - 2 * PAD - 2 * GAP_X) // 3
HEAD = 46
INNER, BOX = 24, 44
TITLE_PX, TEXT_PX, HEAD_PX, TAG_PX, LINE = 23, 19, 16, 13, 28
TEXT_W = COL - 2 * INNER
CARD_H = INNER + BOX + 30 + LINE + INNER

# Lucide-style line icons on a 24 grid, drawn for this file.
ICONS = {
    "browser": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M3 9h18"/>'
               '<circle cx="6.2" cy="6.5" r=".6" fill="currentColor"/><circle cx="8.6" cy="6.5" r=".6" fill="currentColor"/>',
    "programs": '<rect x="3" y="7" width="13" height="11" rx="2"/>'
                '<path d="M8 7V5.5A1.5 1.5 0 0 1 9.5 4h10A1.5 1.5 0 0 1 21 5.5v8a1.5 1.5 0 0 1-1.5 1.5H16"/>',
    "files": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 10l3 2.5L7 15M12.5 15H17"/>',
    "web": '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
    "schedule": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/>',
    "agents": '<circle cx="9" cy="8.5" r="3.2"/><path d="M3.5 19.5c.6-3.2 2.9-5 5.5-5s4.9 1.8 5.5 5"/>'
              '<circle cx="17" cy="9.5" r="2.4"/><path d="M16.6 14.2c2.2.2 3.6 1.8 4 4.3"/>',
    "skills": '<rect x="3.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.6"/>'
              '<rect x="3.5" y="13.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.6"/>',
    "picks": '<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/>',
    "character": '<circle cx="12" cy="12" r="9"/><path d="M8.6 14.4c.9 1.2 2 1.8 3.4 1.8s2.5-.6 3.4-1.8"/>'
                 '<circle cx="9" cy="10" r="1" fill="currentColor"/><circle cx="15" cy="10" r="1" fill="currentColor"/>',
    "memory": '<path d="M7 3.5h10a1 1 0 0 1 1 1V20l-6-3.6L6 20V4.5a1 1 0 0 1 1-1z"/>',
    "model": '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/>'
             '<path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>',
    "languages": '<path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H10l-4 3.5V16H5.5'
                 'A1.5 1.5 0 0 1 4 14.5z"/><path d="M8 8.5h8M8 11.5h5"/>',
}
# The columns, top to bottom; True marks a card that is Windows only.
LAYOUT = [("work", [("browser", True), ("programs", True), ("files", False), ("web", False)]),
          ("own", [("schedule", False), ("agents", False), ("skills", False), ("picks", False)]),
          ("yours", [("character", False), ("memory", False), ("model", False), ("languages", False)])]

# For each language: the column heads, then each card's name and line.
WORDS = {
    "en": {
        "work": "Does the work", "own": "Runs on its own", "yours": "Personal",
        "browser": ("Built-in browser", "Tabs beside the chat; it clicks, types and uploads on pages."),
        "programs": ("Other programs", "Operates other programs' windows through UI Automation."),
        "files": ("Files and commands", "Works in your folders; each turn's changes can be undone."),
        "web": ("Web", "Reads pages and searches the web, no API key needed."),
        "schedule": ("Scheduled tasks", "Reminders, tasks and checks that run on a schedule."),
        "agents": ("Agents", "Custom agents with persistent instructions and their own chats."),
        "skills": ("Skills and MCP", "SKILL.md skills and MCP servers from curated marketplaces."),
        "picks": ("Recommendations", "One recommendation at a time, with the reason."),
        "character": ("A character", "A name and an avatar; on Windows, also a desktop pet."),
        "memory": ("Memory", "Dated facts and plans about you, changed or deleted on request."),
        "model": ("Your model", "Any OpenAI-compatible provider, or Ollama and LM Studio."),
        "languages": ("Ten languages", "The whole interface in ten languages."),
    },
    "zh-CN": {
        "work": "执行任务", "own": "自主运行", "yours": "个人专属",
        "browser": ("内置浏览器", "标签页在对话旁打开，可在网页上点击、输入和上传。"),
        "programs": ("其他程序", "操作其他程序的窗口，基于 UI Automation。"),
        "files": ("文件与命令", "在你的文件夹中工作，每轮改动均可撤销。"),
        "web": ("网页", "读取网页并搜索，无需 API 密钥。"),
        "schedule": ("定时任务", "按周期执行的提醒、任务和检查。"),
        "agents": ("智能体", "带有固定说明的自定义智能体，各有独立对话。"),
        "skills": ("技能与 MCP", "SKILL.md 技能和 MCP 服务器，均有精选市场。"),
        "picks": ("推荐", "每次从公开来源推荐一项，并注明原因。"),
        "character": ("角色", "有名字和形象；在 Windows 上还提供桌宠。"),
        "memory": ("记忆", "以带日期的事实和计划记住你，可随时修改或删除。"),
        "model": ("模型", "任何兼容 OpenAI 接口的服务商，或 Ollama 和 LM Studio。"),
        "languages": ("十种语言", "整个界面支持十种语言。"),
    },
    "zh-TW": {
        "work": "執行任務", "own": "自主執行", "yours": "個人專屬",
        "browser": ("內建瀏覽器", "分頁在對話旁開啟，可在網頁上點擊、輸入和上傳。"),
        "programs": ("其他程式", "操作其他程式的視窗，基於 UI Automation。"),
        "files": ("檔案與命令", "在你的資料夾中工作，每輪變更均可復原。"),
        "web": ("網頁", "讀取網頁並搜尋，無需 API 金鑰。"),
        "schedule": ("排程任務", "按週期執行的提醒、任務和檢查。"),
        "agents": ("智能體", "帶有固定說明的自訂智能體，各有獨立對話。"),
        "skills": ("技能與 MCP", "SKILL.md 技能和 MCP 伺服器，均有精選市集。"),
        "picks": ("推薦", "每次從公開來源推薦一項，並註明原因。"),
        "character": ("角色", "有名字和形象；在 Windows 上還提供桌寵。"),
        "memory": ("記憶", "以附日期的事實和計畫記住你，可隨時修改或刪除。"),
        "model": ("模型", "任何相容 OpenAI 介面的模型供應商，或 Ollama 和 LM Studio。"),
        "languages": ("十種語言", "整個介面支援十種語言。"),
    },
    "ja": {
        "work": "作業をこなす", "own": "自分で動く", "yours": "あなた専用",
        "browser": ("内蔵ブラウザー", "チャット横のタブで、クリックや入力・アップロード。"),
        "programs": ("他のプログラム", "UI Automation で、他のプログラムのウィンドウを操作。"),
        "files": ("ファイルとコマンド", "フォルダー内で作業し、各ターンの変更は元に戻せます。"),
        "web": ("ウェブ", "ページを読み、ウェブを検索。API キーは不要です。"),
        "schedule": ("スケジュールタスク", "リマインダーやタスク、確認をスケジュールに沿って実行。"),
        "agents": ("エージェント", "固定の指示を持つカスタム エージェント。会話も別々です。"),
        "skills": ("スキルと MCP", "SKILL.md のスキル、MCP サーバーを厳選マーケットプレイスで。"),
        "picks": ("おすすめ", "公開情報から一度に 1 件ずつ、理由を添えて紹介します。"),
        "character": ("キャラクター", "名前とアバターを持ち、Windows ではデスクトップペットにも。"),
        "memory": ("記憶", "日付付きの事実と予定を記憶し、頼めば変更や削除をします。"),
        "model": ("モデル", "OpenAI 互換のプロバイダー、または Ollama と LM Studio。"),
        "languages": ("10 か国語", "インターフェース全体が、10 か国語に対応。"),
    },
    "ko": {
        "work": "작업 수행", "own": "스스로 실행", "yours": "개인 맞춤",
        "browser": ("내장 브라우저", "대화 옆 탭에서 클릭, 입력, 업로드를 합니다."),
        "programs": ("다른 프로그램", "UI Automation으로 다른 프로그램의 창을 조작합니다."),
        "files": ("파일과 명령", "내 폴더에서 작업하며 턴마다 변경을 되돌릴 수 있습니다."),
        "web": ("웹", "페이지를 읽고 웹을 검색합니다. API 키는 필요 없습니다."),
        "schedule": ("예약 작업", "알림과 작업, 점검을 일정에 따라 실행합니다."),
        "agents": ("에이전트", "고정 지침을 가진 사용자 지정 에이전트, 각자 대화가 있습니다."),
        "skills": ("스킬과 MCP", "엄선한 마켓플레이스의 SKILL.md 스킬과 MCP 서버를 제공합니다."),
        "picks": ("추천", "공개 출처에서 한 번에 하나씩 이유와 함께 추천합니다."),
        "character": ("캐릭터", "이름과 아바타가 있고, Windows에서는 데스크톱 펫도 제공합니다."),
        "memory": ("기억", "날짜가 붙은 사실과 계획을 기억하며, 요청하면 고치거나 지웁니다."),
        "model": ("모델", "OpenAI 호환 공급자, 또는 Ollama와 LM Studio."),
        "languages": ("10개 언어", "인터페이스 전체를 10개 언어로 쓸 수 있습니다."),
    },
    "es": {
        "work": "Hace el trabajo", "own": "Actúa por sí solo", "yours": "Personal",
        "browser": ("Navegador integrado", "Pestañas junto al chat; hace clic, escribe y sube archivos."),
        "programs": ("Otros programas", "Maneja las ventanas de otros programas con UI Automation."),
        "files": ("Archivos y comandos", "Trabaja en sus carpetas; cada cambio se puede deshacer."),
        "web": ("Web", "Lee páginas y busca en la web, sin clave de API."),
        "schedule": ("Tareas programadas", "Recordatorios, tareas y revisiones según una programación."),
        "agents": ("Agentes", "Agentes personalizados con instrucciones fijas y chats propios."),
        "skills": ("Habilidades y MCP", "Habilidades SKILL.md y servidores MCP del Marketplace."),
        "picks": ("Recomendaciones", "Una recomendación cada vez, de fuentes públicas y con su motivo."),
        "character": ("Un personaje", "Nombre y avatar; en Windows, también una mascota de escritorio."),
        "memory": ("Memoria", "Datos y planes fechados; se cambian o eliminan a petición."),
        "model": ("Su modelo", "Cualquier proveedor compatible con OpenAI, u Ollama y LM Studio."),
        "languages": ("Diez idiomas", "Toda la interfaz en diez idiomas."),
    },
    "fr": {
        "work": "Fait le travail", "own": "Agit seul", "yours": "Personnel",
        "browser": ("Navigateur intégré", "Onglets à côté du chat ; il clique, saisit et téléverse."),
        "programs": ("Autres programmes", "Pilote les fenêtres d'autres programmes via UI Automation."),
        "files": ("Fichiers et commandes", "Travaille dans vos dossiers ; chaque tour est annulable."),
        "web": ("Web", "Lit des pages et cherche sur le web, sans clé API."),
        "schedule": ("Tâches planifiées", "Rappels, tâches et vérifications selon une planification."),
        "agents": ("Agents", "Agents personnalisés, avec consignes et conversations."),
        "skills": ("Compétences et MCP", "Compétences SKILL.md et serveurs MCP sélectionnés."),
        "picks": ("Recommandations", "Une recommandation à la fois, de sources publiques, avec sa raison."),
        "character": ("Un personnage", "Nom et avatar ; sous Windows, aussi un compagnon de bureau."),
        "memory": ("Mémoire", "Faits et projets datés, modifiés ou supprimés sur demande."),
        "model": ("Votre modèle", "Tout fournisseur compatible OpenAI, ou Ollama et LM Studio."),
        "languages": ("Dix langues", "Toute l'interface en dix langues."),
    },
    "de": {
        "work": "Erledigt die Arbeit", "own": "Handelt selbst", "yours": "Persönlich",
        "browser": ("Browser", "Integriert, Tabs neben dem Chat; klickt, tippt, lädt hoch."),
        "programs": ("Andere Programme", "Bedient Fenster anderer Programme per UI Automation."),
        "files": ("Dateien und Befehle", "Arbeitet in Ihren Ordnern; jede Runde ist rückgängig."),
        "web": ("Web", "Liest Seiten und sucht im Web, ohne API-Schlüssel."),
        "schedule": ("Geplante Aufgaben", "Erinnerungen, Aufgaben und Prüfungen nach Zeitplan."),
        "agents": ("Agenten", "Eigene Agenten mit festen Anweisungen und eigenen Chats."),
        "skills": ("Skills und MCP", "SKILL.md-Skills und MCP-Server aus kuratierten Marketplaces."),
        "picks": ("Empfehlungen", "Je eine Empfehlung, mit Begründung."),
        "character": ("Ein Charakter", "Name und Avatar; unter Windows auch ein Desktop-Haustier."),
        "memory": ("Gedächtnis", "Datierte Fakten und Pläne, auf Wunsch geändert oder gelöscht."),
        "model": ("Ihr Modell", "Jeder OpenAI-kompatible Anbieter oder Ollama und LM Studio."),
        "languages": ("Zehn Sprachen", "Die ganze Oberfläche in zehn Sprachen."),
    },
    "pt-BR": {
        "work": "Faz o trabalho", "own": "Age sozinho", "yours": "Pessoal",
        "browser": ("Navegador integrado", "Abas ao lado do chat; ele clica, digita e envia arquivos."),
        "programs": ("Outros programas", "Opera janelas de outros programas com UI Automation."),
        "files": ("Arquivos e comandos", "Trabalha nas suas pastas; cada turno pode ser desfeito."),
        "web": ("Web", "Lê páginas e pesquisa na web, sem chave de API."),
        "schedule": ("Tarefas agendadas", "Lembretes, tarefas e verificações conforme uma agenda."),
        "agents": ("Agentes", "Agentes personalizados com instruções fixas e chats próprios."),
        "skills": ("Habilidades e MCP", "Habilidades SKILL.md e servidores MCP do Marketplace."),
        "picks": ("Recomendações", "Uma recomendação por vez, de fontes públicas, com o motivo."),
        "character": ("Um personagem", "Nome e avatar; no Windows, um mascote de área de trabalho."),
        "memory": ("Memória", "Fatos e planos datados, alterados ou excluídos a pedido."),
        "model": ("Seu modelo", "Qualquer provedor compatível com OpenAI, ou Ollama e LM Studio."),
        "languages": ("Dez idiomas", "Toda a interface em dez idiomas."),
    },
    "ru": {
        "work": "Делает работу", "own": "Действует сам", "yours": "Персонально",
        "browser": ("Браузер", "Вкладки рядом с чатом; кликает, вводит текст, загружает."),
        "programs": ("Другие программы", "Управляет окнами других программ через UI Automation."),
        "files": ("Файлы и команды", "Работает в ваших папках; ходы можно отменить."),
        "web": ("Веб", "Читает страницы и ищет в вебе, ключ API не нужен."),
        "schedule": ("Задачи по расписанию", "Напоминания, задачи и проверки по расписанию."),
        "agents": ("Агенты", "Настраиваемые агенты со своими инструкциями и чатами."),
        "skills": ("Навыки и MCP", "Навыки SKILL.md и MCP-серверы из Маркетплейса."),
        "picks": ("Рекомендации", "По одной рекомендации, с указанием причины."),
        "character": ("Персонаж", "Имя и аватар; в Windows также питомец на рабочем столе."),
        "memory": ("Память", "Факты и планы с датами; меняются и удаляются."),
        "model": ("Ваша модель", "Любой поставщик, совместимый с OpenAI, либо Ollama и LM Studio."),
        "languages": ("Десять языков", "Весь интерфейс на десяти языках."),
    },
}
# The system fonts each script is drawn in, as an <img> of an SVG can use no web font.
FONTS = {
    "zh-CN": "'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Segoe UI', sans-serif",
    "zh-TW": "'PingFang TC', 'Microsoft JhengHei', 'Noto Sans CJK TC', 'Segoe UI', sans-serif",
    "ja": "'Hiragino Sans', 'Yu Gothic UI', 'Meiryo', 'Noto Sans CJK JP', 'Segoe UI', sans-serif",
    "ko": "'Apple SD Gothic Neo', 'Malgun Gothic', 'Noto Sans CJK KR', 'Segoe UI', sans-serif",
}
LATIN = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif"
NO_START = set("，。、；：！？）」』》,.;:!?)")


def width(text: str, px: float) -> float:
    """An estimate of the drawn width: full-width characters a whole em, Latin by rough shape."""
    total = 0.0
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            total += 1.0
        elif ch == " ":
            total += 0.28
        elif ch in "iljt.,:;'|!()":
            total += 0.3
        elif ch in "mwMW":
            total += 0.86
        elif ch.isupper() or ch.isdigit():
            total += 0.64
        elif "Ѐ" <= ch <= "ӿ":
            total += 0.58
        else:
            total += 0.53
    return total * px


def tokens(text: str) -> list[str]:
    """Words with their trailing space; each full-width character on its own."""
    out, word = [], ""
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            if word:
                out.append(word)
                word = ""
            out.append(ch)
        else:
            word += ch
            if ch == " ":
                out.append(word)
                word = ""
    if word:
        out.append(word)
    return out


def wrap(text: str, px: float, room: float) -> list[str]:
    """Greedy, except that a line of full-width script breaks after a clause's comma when both halves fit, so a
    word is never split across the lines (Chinese has no spaces to break at)."""
    for mark in "，；、":
        if mark in text:
            head, _, tail = text.partition(mark)
            head += mark
            if width(head, px) <= room and width(tail, px) <= room:
                return [head, tail]
    lines = [""]
    for token in tokens(text):
        if lines[-1] and width(lines[-1] + token.rstrip(), px) > room and token[0] not in NO_START:
            lines.append("")
        lines[-1] += token
    return [line.strip() for line in lines]


def svg(code: str) -> str:
    words, font = WORDS[code], FONTS.get(code, LATIN)
    upper = code not in FONTS
    height = TOP + HEAD + 4 * CARD_H + 3 * GAP_Y + PAD
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" role="img" '
        f'aria-label="{escape(", ".join(words[k][0] for _, cards in LAYOUT for k, _ in cards))}">',
        '<defs><linearGradient id="ground" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#f7f8fa"/><stop offset="1" stop-color="#eceef2"/></linearGradient>'
        '<filter id="lift" x="-10%" y="-10%" width="120%" height="130%">'
        '<feDropShadow dx="0" dy="2" stdDeviation="5" flood-color="#0f172a" flood-opacity=".06"/></filter></defs>',
        f'<rect width="{W}" height="{height}" rx="24" fill="url(#ground)"/>',
        f'<g font-family="{escape(font)}">',
    ]
    for column, (head, cards) in enumerate(LAYOUT):
        x = PAD + column * (COL + GAP_X)
        label = words[head].upper() if upper else words[head]
        spacing = ' letter-spacing="1.4"' if upper else ' letter-spacing="1"'
        parts.append(f'<text x="{x + 4}" y="{TOP + 26}" font-size="{HEAD_PX}" font-weight="600" fill="#6b7280"'
                     f'{spacing}>{escape(label)}</text>')
        for row, (key, windows) in enumerate(cards):
            y = TOP + HEAD + row * (CARD_H + GAP_Y)
            title, line = words[key]
            lines = wrap(line, TEXT_PX, TEXT_W)
            if len(lines) > 2:
                raise SystemExit(f"{code}: {key} runs to {len(lines)} lines: {lines}")
            parts.append(f'<g transform="translate({x} {y})">')
            parts.append(f'<rect width="{COL}" height="{CARD_H}" rx="16" fill="#fff" stroke="#e5e7eb" '
                         'filter="url(#lift)"/>')
            parts.append(f'<rect x="{INNER}" y="{INNER}" width="{BOX}" height="{BOX}" rx="12" fill="#f1f3f6"/>')
            parts.append(f'<g transform="translate({INNER + 9} {INNER + 9}) scale(1.08)" color="#374151" fill="none" '
                         f'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
                         f'{ICONS[key]}</g>')
            title_x = INNER + BOX + 14
            room = COL - INNER - title_x - (width("Windows", TAG_PX) + 12 if windows else 0)
            # A long name is set smaller to stay on its line, never under 19px.
            title_px = TITLE_PX
            while width(title, title_px) > room and title_px > 19:
                title_px -= 1
            if width(title, title_px) > room:
                raise SystemExit(f"{code}: {key}'s name does not fit its line")
            parts.append(f'<text x="{title_x}" y="{INNER + 30}" font-size="{title_px}" font-weight="600" '
                         f'fill="#111827">{escape(title)}</text>')
            if windows:
                parts.append(f'<text x="{COL - INNER}" y="{INNER + 29}" font-size="{TAG_PX}" text-anchor="end" '
                             f'fill="#9ca3af" font-family="{escape(LATIN)}">Windows</text>')
            for i, text in enumerate(lines):
                parts.append(f'<text x="{INNER}" y="{INNER + BOX + 30 + i * LINE}" font-size="{TEXT_PX}" '
                             f'fill="#4b5563">{escape(text)}</text>')
            parts.append("</g>")
    parts.append("</g></svg>")
    return "\n".join(parts) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="")
    args = parser.parse_args(argv)
    for code in WORDS:
        if args.only and code not in args.only.split(","):
            continue
        path = OUT / f"features-{code}.svg"
        path.write_text(svg(code), encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT).as_posix())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
