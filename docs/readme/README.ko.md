<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a> · <b>한국어</b> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.pt-BR.md">Português</a> · <a href="README.ru.md">Русский</a></sub></p>

<p align="center"><img src="../../mibo/static/app.png" alt="" width="80" height="80"></p>

<h1 align="center">Mibo</h1>

<p align="center"><b>내 컴퓨터에서 실행되는 오픈 소스 개인 AI 에이전트</b></p>

<p align="center">문서를 만들고, 파일을 정리하고, 웹을 조사하고, 정해진 시간에 작업을 실행합니다.<br>Windows에서는 사용 중인 브라우저와 다른 프로그램도 조작하고, 화면에서 조작할 위치를 알려 줍니다.</p>

<p align="center"><a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="windows-dark.svg"><img src="windows.svg" alt="Windows용 다운로드" height="46"></picture></a>&nbsp;&nbsp;<a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="mac-dark.svg"><img src="mac.svg" alt="macOS용 다운로드" height="46"></picture></a></p>

<p align="center"><sub>Windows 10 / 11 · macOS(Apple 실리콘) · <a href="#소스에서-실행">Linux(소스에서 실행)</a> · 무료 · Apache License 2.0</sub></p>

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="Mibo 창(영어 화면). 왼쪽은 대화로, 문서 폴더의 4분기 매출로 프레젠테이션을 만들어 달라는 요청과 완성된 파일이 담긴 답변이 있다. 오른쪽은 그 슬라이드로, 표지와 실적 수치, 월별 차트가 보인다." width="100%"></picture><br><sub>Windows용 영어 화면이며, 내용은 예시입니다</sub></p>

## 주요 기능

**문서 작성**<br>
프레젠테이션, Word 문서, 통합 문서, 차트를 내용에 맞는 디자인으로 만듭니다. 모두 Office에서 편집할 수 있습니다. 기존 프레젠테이션과 서식 파일에 이어서 만들 수도 있습니다. Office나 Python을 설치할 필요가 없습니다.

**파일**<br>
컴퓨터의 파일을 찾고, 정리하고, 편집합니다. 답변마다 변경 내용이 표시되며 실행을 취소할 수 있습니다.

**브라우저와 데스크톱 프로그램(Windows)**<br>
이미 로그인된 내 브라우저에서 양식을 작성하고, 페이지를 비교하고, 다른 작업을 완료합니다. 설치된 프로그램도 조작합니다. 화면 위쪽의 막대에 현재 단계가 표시되며 언제든지 중지할 수 있습니다. Edge, Chrome, Firefox에서 테스트했습니다.

**화면 안내(Windows)**<br>
사용 중인 창 위에 선, 화살표, 짧은 설명을 그려 클릭할 곳과 입력할 내용을 알려 줍니다. 각 단계는 직접 진행하며, 나머지를 Mibo에 맡길 수도 있습니다.

<p align="center"><img src="works-en.webp" alt="Mibo가 브라우저에서 도서관 회의실 예약 양식을 작성하는 모습. 화면 위쪽 막대에 현재 단계와 중지 버튼이 있다." width="410"> <img src="shows-en.webp" alt="Mibo가 도서 대출 연장 방법을 알려 주는 모습. ‘Renew all’ 버튼에 동그라미가 그려지고 짧은 설명이 붙어 있다. 화면 위쪽 막대에서 나머지를 맡길 수 있다." width="410"></p>

**웹 조사**<br>
웹을 검색하고 페이지와 문서를 읽은 뒤 출처 링크와 함께 답합니다. 검색 서비스에 가입할 필요가 없습니다.

**예약 작업**<br>
정한 시간에 작업을 실행하고, 웹페이지와 가격, 폴더의 변화를 확인하여 결과를 대화나 휴대전화로 보냅니다.

<p align="center"><img src="files-en.webp" alt="다운로드 폴더를 종류별로 정리한 결과. 이동한 파일 11개가 하나씩 표시되고 실행 취소 버튼이 있다" width="410"> <img src="schedule-en.webp" alt="매일 뉴스 요약. 만들어진 예약 작업과, 다음 날 아침 출처 링크와 함께 온 첫 결과" width="410"></p>

**빠른 실행**<br>
Windows에서는 Ctrl+Alt+Space, Mac에서는 ⌃⇧Space를 누르면 어떤 프로그램 위에서도 열립니다.

**메모리**<br>
대화에 나온 사실과 계획을 저장하여 이후 작업에 사용합니다. 언제든지 변경하거나 삭제할 수 있습니다.

**스킬과 커넥터**<br>
`SKILL.md` 스킬로 기능을 추가하고, MCP 커넥터로 메일, 캘린더, 메모 등의 서비스에 연결합니다.

**에이전트와 캐릭터**<br>
각각의 지침과 대화를 가진 에이전트를 여러 개 만들 수 있습니다. 다른 캐릭터는 팩으로 추가하거나 [캐릭터 디자인 키트](../../docs/character-kit/README.md)(영어)로 직접 만들 수 있습니다.

## 개인 정보와 안전

- **로컬 저장:** 대화, 메모리, 로그인 정보는 내 컴퓨터에 저장됩니다. Mibo 계정은 필요하지 않습니다.
- **데이터 전송:** 답변에 필요한 내용은 선택한 모델 제공업체로 전송됩니다. 로컬 모델을 사용하면 컴퓨터 밖으로 나가지 않습니다. [데이터와 네트워크](../../.github/SECURITY.md)(영어)
- **작업 검토:** 읽기만 하거나 되돌릴 수 있는 작업은 바로 실행됩니다. 그 밖의 작업은 먼저 별도의 검토를 거칩니다. 검토에는 요청과 작업 내용이 전달되며, 읽은 페이지와 파일의 전문은 전달되지 않습니다.
- **승인:** 결제, 영구 삭제, 계정 보안 변경, 접근 권한 부여, 개인 정보 제공, 법적 구속력이 있는 제출은 매번 승인이 필요합니다.
- **민감한 정보:** Mibo는 비밀번호, 인증 코드, 결제 정보를 입력하지 않습니다. 이 단계는 직접 완료합니다.
- **실행 취소:** 파일 변경은 최대 30일 동안 되돌릴 수 있습니다. 복원할 수 없는 파일은 목록으로 표시됩니다.

검토는 선택한 모델이 수행하므로 오류가 있을 수 있습니다. 내 브라우저에서 Mibo는 로그인된 모든 계정을 사용할 수 있으며, 페이지가 백그라운드에서 전송하는 내용은 볼 수 없습니다. 중요한 작업은 결과를 확인하십시오. [권한과 검토 규칙](RULES.ko.md)

## 모델과 비용

Mibo는 무료입니다. 모델 사용에는 선택한 제공업체의 약관과 요금이 적용됩니다.

| 연결 방법 | 비용과 조건 |
|---|---|
| **API 키** | 제공업체가 요금을 청구하며 Mibo에서 월 한도를 설정할 수 있습니다. 앱은 제공업체 16곳을 이름순으로 보여 주며 OpenAI와 호환되는 다른 주소도 사용할 수 있습니다. Gemini, Groq, OpenRouter, Zhipu GLM에는 무료 한도가 있습니다. |
| **계정 로그인**(OpenAI, OpenRouter) | OpenAI: ChatGPT Go, Plus, Pro 또는 Business 요금제가 필요하며 사용량은 요금제 한도에 포함됩니다. OpenRouter: 무료 모델을 하루 50회 요청까지 사용할 수 있습니다. 작업 하나에 여러 번의 요청이 쓰일 수 있으며, 일부 제공업체는 받은 데이터를 보관합니다. |
| **로컬 모델**(LM Studio, Ollama) | 무료. 컨텍스트 길이를 32,000 이상으로 설정해야 합니다. |

대화와 웹 검색을 제외한 모든 기능에는 도구 호출을 지원하는 모델이 필요합니다.

## 설치

1. [최신 릴리스](https://github.com/wangkant/mibo/releases/latest)를 다운로드하여 엽니다.
   - **Windows**<br>
     설치 프로그램에 코드 서명이 없습니다. SmartScreen이 실행을 막으면 **추가 정보**를 선택한 다음 **실행**을 선택합니다.
   - **macOS**<br>
     `mibo.app`을 ‘응용 프로그램’ 폴더로 드래그합니다. Apple의 공증을 받지 않은 앱이므로 처음 열 때 ‘시스템 설정 › 개인정보 보호 및 보안’에서 **그래도 열기**를 선택합니다.
2. 첫 화면에서 모델을 연결합니다.
3. 작업을 입력합니다. 예: `다운로드 폴더를 종류별로 정리해 줘`

릴리스는 GitHub Actions가 [이 저장소에서 빌드](https://github.com/wangkant/mibo/actions/workflows/release.yml)합니다. 새 버전은 앱에서 안내합니다. 데이터는 사용자 폴더의 `mibo` 폴더에 저장되며, 제거할 때 삭제를 선택하지 않으면 그대로 남습니다.

### 시스템 요구 사항

| 플랫폼 | 요구 사항 | 브라우저와 데스크톱 프로그램, 화면 안내 |
|---|---|---|
| **Windows** | Windows 10 또는 11(x64). 관리자 권한 불필요 | 지원 |
| **macOS** | Apple 실리콘 | 지원 안 함 |
| **Linux** | Python 3.10–3.14, [소스에서 실행](#소스에서-실행) | 지원 안 함 |

예약 작업은 Mibo가 실행 중일 때 수행됩니다. 놓친 작업은 Mibo가 다시 실행되면 한 번 수행됩니다.

### 소스에서 실행

<details>
<summary>Linux와 macOS용 안내</summary>

<br>

Debian과 Ubuntu에서는 먼저 필요한 시스템 패키지를 설치합니다.

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

그런 다음 Mibo를 설치하고 시작합니다.

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

</details>

## 문서

[변경 내역](../../CHANGELOG.md)(영어) · [권한과 검토 규칙](RULES.ko.md) · [보안 정책과 데이터 흐름](../../.github/SECURITY.md)(영어)

## 기여

문제 신고와 기능 제안은 [Issues](https://github.com/wangkant/mibo/issues)에 남겨 주십시오. 개발 환경과 테스트는 [기여 안내](../../.github/CONTRIBUTING.md)(영어)를 참고하십시오. 보안 취약점은 [보안 정책](../../.github/SECURITY.md)(영어)에 따라 비공개로 신고해 주십시오.

## 라이선스

Copyright Qiankang (Kant) Wang. Mibo는 [Apache License 2.0](../../LICENSE)에 따라 제공됩니다. 타사 구성 요소에는 [각각의 라이선스](../../NOTICE)가 적용되고, 캐릭터 팩의 그림에는 [CC BY-NC-SA 4.0](../../data/characters/README.md)이 적용됩니다. Mibo는 어떠한 보증도 없이 ‘있는 그대로’ 제공됩니다. 독립 프로젝트이며, 이 페이지에 언급된 회사와 관련이 없습니다.

<a href="https://github.com/wangkant/mibo/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a> <a href="https://github.com/wangkant/mibo/releases/latest"><img src="https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release" alt="Release"></a>
