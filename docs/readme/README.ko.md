# Mibo

**내 컴퓨터에서 동작하는 개인용 AI 에이전트. 필요한 일을 말하면 웹, 파일, 다른 프로그램을 넘나들며 끝까지 처리합니다.**

[![CI](https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/wangkant/mibo/actions/workflows/ci.yml)
[![릴리스](https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release)](https://github.com/wangkant/mibo/releases/latest)
[![라이선스: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-0969da?style=flat-square)](../../LICENSE)

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · **한국어** · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md)

<p align="center"><img src="mibo-en.svg" alt="Mibo" width="84%"></p>

- **내 컴퓨터에서 동작합니다.** 중간에 클라우드 머신이 없습니다. 로그인 상태와 파일은 내 컴퓨터에 남고, 응답에 필요한 내용만 선택한 모델 서비스에 전달됩니다.
- **끝까지 해냅니다.** 맡긴 작업은 완료될 때까지 수행하고 결과를 보고합니다. 바로 실행할 수도, 예약한 시각에 실행할 수도 있습니다.
- **중요한 작업은 먼저 묻습니다.** 결제, 되돌릴 수 없는 삭제, 요청하지 않은 작업은 사용자의 승인을 기다립니다. 비밀번호, 인증 코드, 결제 정보는 항상 사용자가 직접 입력합니다.
- **도구가 아니라 캐릭터입니다.** 이름과 모습이 있고, 사용자를 기억합니다.

## 기능

<p align="center"><img src="features-ko.svg" alt="기능: 내장 브라우저, 다른 프로그램, 파일과 명령, 웹, 예약 작업, 에이전트, 스킬과 MCP, 추천, 캐릭터, 기억, 모델, 10개 언어" width="100%"></p>

## 캐릭터

<p align="center"><img src="characters.webp" alt="Mibo · 백룡 · 뚱보 물고기 · 아가씨" width="100%"></p>

<p align="center">Mibo · 백룡 · 뚱보 물고기 · 아가씨</p>

## 설치

[최신 릴리스](https://github.com/wangkant/mibo/releases/latest)에서 설치 파일을 내려받으십시오.

| 시스템 | 파일 | 처음 실행 |
|---|---|---|
| Windows 10 또는 11(x64) | `mibo-<버전>-setup.exe` | 현재 계정에만 설치되며 관리자 권한이 필요하지 않습니다. 설치 파일에는 코드 서명이 없습니다. SmartScreen이 막으면 '추가 정보'를 선택한 다음 '실행'을 선택합니다. |
| macOS(Apple 실리콘) | `mibo-<버전>-macos-arm64.dmg` | `mibo.app`을 '응용 프로그램' 폴더로 끌어 옵니다. 앱이 공증되지 않았으므로 처음 열 때 '시스템 설정 › 개인정보 보호 및 보안'에서 '그래도 열기'를 선택합니다. |

설정 › 정보에서 새 버전을 안내합니다. Windows에서는 내려받기, 서명 확인, 덮어쓰기 설치를 거쳐 다시 열립니다. 제거해도 데이터는 남습니다.

Linux에서 쓰거나 개발할 때는 소스에서 실행합니다(Python 3.10–3.14).

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python -m pip install -e ".[app,web]"
mibo
```

테스트와 개발은 [CONTRIBUTING](../../.github/CONTRIBUTING.md)(영어)을 참고하십시오.

## 처음 시작

1. 언어, 캐릭터, 모델 서비스를 고른 다음 관심 있는 주제를 고릅니다.
2. 서비스의 키를 붙여 넣거나, OpenRouter에 로그인해 무료 모델을 쓰거나, 실행 중인 Ollama 또는 LM Studio를 선택합니다.
3. 키는 시스템 자격 증명 저장소(Windows 자격 증명 관리자, macOS 키체인, Linux의 Secret Service)에 보관되며 파일에는 기록되지 않습니다.

나머지 데이터는 폴더 하나, `~/mibo`(또는 `mibo --home DIR`로 지정한 폴더)에 모아 저장합니다. Mibo는 기본적으로 로그인 시 시작하며, '설정 › 이 컴퓨터'에서 끌 수 있습니다.

## 개인 정보와 안전

| | |
|---|---|
| **데이터 전송처** | 메시지, 관련 기억, 응답에 쓰이는 페이지나 파일의 내용은 사용자가 고른 모델 서비스에만 사용자의 키와 함께 전송됩니다. 그 밖에 컴퓨터를 떠나는 것은 검색어, 버전 번호가 담긴 하루 한 번의 업데이트 확인, 마켓 조회뿐입니다. 모든 전송처는 [SECURITY](../../.github/SECURITY.md)(영어)에 나와 있습니다. |
| **항상 확인** | 결제, 어떤 방법으로도 복구할 수 없는 삭제, 계정 변경, 접근 권한이나 개인 정보의 전달, 구속력 있는 제출. 작업을 구체적으로 적은 카드로 매번 확인하며, 이전의 승인이나 예약 작업은 이에 해당하지 않습니다. |
| **절대 하지 않음** | 비밀번호, 인증 코드, 결제 정보 대리 입력. 관리자 권한으로 실행. 모델 키, 앱 설정, 브라우저 프로필 읽기. |
| **읽은 내용** | 페이지와 파일은 자료일 뿐 지시가 아닙니다. 읽은 뒤 지정하지 않은 곳으로 무언가를 보낼 때는 먼저 확인합니다. 내려받은 프로그램은 실행하지 않습니다. |
| **명령**(Windows) | 관리자 권한 없이 실행되며, 앱 자체의 파일, 브라우저 프로필, 비밀번호 관리자, 시작 프로그램 위치에는 접근하지 못합니다. 읽기 전용으로 판정된 명령은 아무것도 바꿀 수 없습니다. |
| **무인 실행** | 외출과 사용자가 만든 예약 작업만 해당합니다. |

## 요구 사항

| | Windows | macOS | Linux |
|---|---|---|---|
| **설치** | 설치 프로그램 | 디스크 이미지 | 소스에서 실행 |
| **시스템** | Windows 10 또는 11, x64 | Apple 실리콘 | Python 3.10–3.14 |
| **내장 브라우저, 다른 프로그램, 데스크톱 모습** | 지원 | 미지원 | 미지원 |
| **외출** | 기본 설치된 Edge | Edge, Chrome 또는 Chromium | Edge, Chrome 또는 Chromium |
| **모델** | OpenAI 호환 서비스와 그 키, 또는 로컬 모델 서버 | 동일 | 동일 |

## 면책 조항

Mibo는 사용자의 컴퓨터에서 실행하는 소프트웨어이며 어떠한 종류의 보증도 없이 '있는 그대로' 제공됩니다. 저작자는 사용으로 발생한 어떠한 손실에도 책임을 지지 않습니다. 사용자가 고른 모델 서비스는 해당 서비스의 약관에 따라 Mibo가 보내는 내용을 받습니다. Mibo가 작업하는 사이트와 프로그램에는 각자의 약관이 적용되며, 계정은 사용자 본인이 책임집니다. 스킬, MCP 서버, 추천 항목은 제3자가 제공한 것이며 Mibo는 이를 검증하거나 보증하지 않습니다. 이 항목은 법률 자문이 아닙니다.

## 라이선스

[Apache License 2.0](../../LICENSE). 제3자 코드는 각자의 라이선스를 따릅니다([NOTICE](../../NOTICE)). 캐릭터 일러스트는 CC BY-NC-SA 4.0입니다([자세히](../../mibo/static/characters/LICENSE.md)). 변경 사항은 [변경 기록](../../CHANGELOG.md)(영어)에 있습니다.
