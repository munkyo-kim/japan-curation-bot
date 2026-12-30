# 사용자 설정 체크리스트 — 딱 3단계

코드·워크플로우는 이미 비공개 저장소 `munkyo-kim/japan-curation-bot` 에 올라가 있습니다.
직접 하실 일은 아래 3가지뿐이고, 10분이면 끝납니다.

---

## 1단계. GitHub 비공개 저장소 확인 & Pickle 앱 연결

- 저장소 주소: <https://github.com/munkyo-kim/japan-curation-bot> (Private)
- Pickle 앱이 이 저장소를 볼 수 있게 연결합니다.
  - <https://github.com/apps/pickle/installations/new> → **Only select repositories** → `japan-curation-bot` 체크 → Install/Approve
  - (Pickle 앱의 GitHub 연결 화면에서도 같은 곳으로 갑니다.)
- 기존 가계부 저장소(`house-account-book-daily-meal`)와는 **완전히 별개**이고, 건드리지 않습니다.
- **확인**: 저장소 첫 화면에 `README.md`, `config.json`, `collector.py`, `docs/`, `output/` 가 보이면 OK.
- ⚠️ **워크플로우 파일 1개만 GitHub 웹에서 한 번 추가**해 주세요.
  Pickle GitHub 앱 토큰에는 `workflows` 권한이 없어서 `.github/workflows/daily_digest.yml` 자동 푸시가 GitHub에 막혔습니다. (나머지 코드는 이미 올라가 있음)
  1. <https://github.com/munkyo-kim/japan-curation-bot/new/main?filename=.github/workflows/daily_digest.yml> 열기
  2. 파일 이름이 `.github/workflows/daily_digest.yml` 인지 확인
  3. 저장소의 [`docs/daily_digest.workflow.yml`](../docs/daily_digest.workflow.yml) 내용을 **전부 복사해서** 붙여넣기 → 오른쪽 위 **Commit changes**
  - (대안) Pickle 앱 GitHub 연결 화면에서 Actions(워크플로) 쓰기 권한을 켜면 Pickle이 대신 올려 줄 수 있습니다.

## 2단계. 텔레그램 봇 만들기 + 채널 관리자 등록

1. 텔레그램에서 **`@BotFather`** 검색 → 대화 → `/newbot` → 봇 이름(예: `일본 큐레이션 봇`)과 아이디(예: `jp_curation_bot`) 입력
   → `123456789:AA...` 형태의 **토큰**을 받습니다.
   - ⚠️ 이 토큰은 채팅·메모·스크린샷 어디에도 붙여넣지 말고, 바로 3단계의 GitHub Secrets에만 넣으세요.
2. 텔레그램에서 **새 채널**을 만듭니다 (예: `✈️ 일본 여행·항공권·엔화·신상 굿즈`). 공개/비공개 아무거나 OK.
3. 채널 → **관리자** → 관리자 추가 → 방금 만든 봇 선택 → 권한에서 **"메시지 게시"** 를 켜고 저장합니다.

## 3단계. GitHub Secrets 등록 → 수동 실행 테스트

저장소 → **Settings → Secrets and variables → Actions → New repository secret** 에 두 개를 등록합니다.

| Secret 이름 | 넣을 값 |
|---|---|
| `TELEGRAM_BOT_TOKEN` | 2단계에서 `@BotFather` 가 준 봇 토큰 |
| `TELEGRAM_CHAT_ID` | 공개 채널이면 `@채널아이디` (예: `@jp_curation`), 비공개 채널이면 `-100...` 숫자 ID |

- **비공개 채널 ID 찾는 법**: 텔레그램 웹(`web.telegram.org`)에서 채널을 열면 주소창 `#` 뒤의 숫자(`-100...`), 또는 채널 글의 링크 복사(`t.me/c/1234567890/1`)에서 `c/` 뒤 숫자 앞에 `-100` 을 붙이면 됩니다.
- **테스트 순서**:
  1. 저장소 → **Actions** → `Daily Japan Curation Digest` → **Run workflow** → `dry_run` 에 체크 → 실행 → 끝나면 실행 기록 아래 `digest-N` Artifact를 받아 다이제스트 확인 (발송 없음)
  2. 같은 화면에서 **Run workflow** → `dry_run` 체크 해제 → 실행 → **텔레그램 채널에 다이제스트가 도착하면 완료!** 🎉

이후로는 매일 **08:30 / 20:30 (KST)** 에 자동으로 발행됩니다.

---

### 안 될 때 빠른 확인

- **`--send 에는 TELEGRAM_BOT_TOKEN 과 TELEGRAM_CHAT_ID 환경변수가 모두 필요합니다`** 로 실패 → 3단계 Secret 이름 오타 확인 (대소문자 정확히).
- **`텔레그램 발송 실패 (HTTP 403)`** → 봇이 채널 관리자가 아니거나 "메시지 게시" 권한이 꺼져 있음. 2단계 3번 다시 확인.
- **`텔레그램 발송 실패 (HTTP 400) ... chat not found`** → `TELEGRAM_CHAT_ID` 값 확인 (`@채널아이디` 또는 `-100...`). 봇을 채널에 추가하기 전에 만들어 둔 ID라면 다시 복사.
- **워크플로우가 목록에 안 보임** → Actions 탭이 꺼져 있을 수 있음. 저장소 Actions 탭에서 "I understand my workflows, go ahead and enable them" 클릭.
- **예약 실행이 몇 분 늦게 도는 건 정상** (GitHub 무료 러너 특성, 보통 1~15분 지연).
