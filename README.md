# ✈️ 일본 여행·항공권·엔화·신상 굿즈 — 자동 큐레이션 MVP

텔레그램 채널에 **매일 아침·저녁(08:30 / 20:30 KST)** 한 번씩, 일본 여행에 쓸 만한 소식만 골라 올려 주는
**0원 운영** 자동 큐레이션 파이프라인입니다.

- 💴 **오늘의 엔화**: 무료 공개 환율 API로 100엔당 원화 환율을 조회하고, 목표가(기본 900원) 이하면 강조 표시
- ✈️ **항공권·여행**: 일본 항공권 특가·여행 특가 소식 (제목 + 출처 + 원문 링크)
- 🎁 **치이카와·피규어·신상 굿즈**: 치이카와(ちいかわ)·원피스 피규어·일본 신상 굿즈 발매 소식
- 🇯🇵 **일본어 제목 한국어 번역**: 히라가나·가타카나가 섞인 일본어 제목만 무료 번역 API 로 한국어로 바꿔 표시 (비용 0원, 실패하면 원문 그대로)
- 📨 **하루 1장(1개 메시지)**: 항공권·여행 4 + 환율·엔화 2 + 굿즈 5~6 = **11건 내외**를 텔레그램 한 메시지(3,900자 이내)에 담는다
- 📌 **면책·표기**: "조회 시점 기준, 변동 가능" 면책 문구 기본 포함, 제휴 대가성 문구는 토글(`include_affiliate_notice`)

> ⚠️ 이 저장소는 기존 가계부 저장소(`house-account-book-daily-meal`)와 **완전히 별개**입니다. 건드리지 않습니다.

---

## 1. 아키텍처 한눈에

```
        [GitHub Actions · cron 08:30 / 20:30 KST + 수동 실행(workflow_dispatch)]
                                   │
                                   ▼
                   python3 collector.py --send
                                   │
      ┌────────────────────────────┼─────────────────────────────┐
      ▼                            ▼                             ▼
 open.er-api.com/v6/latest/JPY   Google News RSS (7개 피드)   (실패 시 frankfurter.dev 폴백)
  └ 100엔당 KRW → 목표가 비교       └ 최신순 정렬 · 중복/오래된 기사 제거
      │                            │
      └──────────────┬─────────────┘
                     ▼
        다이제스트 렌더링 (Markdown 파일 + Telegram HTML)
                     │
          ┌──────────┴──────────┐
          ▼                     ▼
  output/digest_*.md      Telegram Bot API sendMessage
  (Artifact 로 보관)        (4096자 제한 → 블록 단위 자동 분할, 429는 대기 후 재시도)
                                └ state/sent_links.json (14일) 으로 같은 기사 중복 발송 방지
```

- **서버 없음**: 전부 GitHub Actions 무료 러너에서 실행됩니다.
- **외부 라이브러리 없음**: Python 3.12 표준 라이브러리만 사용 (`urllib`, `xml.etree`, `json`, `zoneinfo` …). `pip install` 단계가 없어 실행이 가볍습니다.
- **드라이런 기본값**: `--send` 플래그와 `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` 환경변수가 **모두** 있을 때만 발송합니다.
  환경변수만 있고 `--send` 가 없으면 발송하지 않으며, `--send` 인데 환경변수가 없으면 코드 2로 즉시 종료합니다.

## 2. 파일 구조

```
japan-curation-bot/
├── README.md                          ← 이 문서
├── config.json                        ← 환율 목표가 · RSS 피드 목록 · 문구 템플릿 (여기만 고치면 운영 변경)
├── collector.py                       ← 수집·환율·렌더링·텔레그램 발송 (표준 라이브러리만)
├── .github/workflows/daily_digest.yml ← 08:30 / 20:30 KST 예약 + 수동 실행
├── docs/user-setup-checklist.md       ← 사용자가 직접 할 일 3단계
├── docs/daily_digest.workflow.yml     ← 워크플로 파일 사본 (GitHub 웹에서 .github/workflows/ 로 옮겨 올릴 때 사용)
├── output/sample_digest.md            ← 드라이런으로 만든 오늘자 샘플 (실제 환율·실제 RSS)
└── .gitignore
```

## 3. 0원 운영 원칙

| 구성요소 | 쓰는 것 | 비용 |
|---|---|---|
| 스케줄러·실행 | GitHub Actions (ubuntu-latest, Public 저장소 무제한 / Private 무료 2,000분/월) | 0원 — 하루 2회 × 1분 남짓 = 월 60~120분, 한도 내 충분 |
| 환율 | `open.er-api.com` 무료 엔드포인트 (실패 시 `api.frankfurter.dev` 폴백) | 0원, API 키 불필요 |
| 뉴스·굿즈 소식 | Google News RSS 검색 피드 7개 | 0원, 키 불필요 |
| 일본어 제목 번역 | `api.mymemory.translated.net` 무료 엔드포인트 (실패 시 `translate.googleapis.com` 폴백) | 0원, API 키 불필요 · 하루 10건 남짓(0.3초 간격)만 요청 |
| 발행 | Telegram Bot API `sendMessage` | 0원 |
| 저장소 | GitHub Private 저장소 | 0원 |
| DB·도메인·서버 | 사용 안 함 (상태는 `state/sent_links.json` 하나뿐) | 0원 |

운영 원칙:
1. **유료 API·서버·DB를 추가하지 않는다.** 필요하면 무료 한도 안에서 대체재를 찾는다.
2. **요청은 하루 2회, 피드당 1번.** 과도한 크롤링·스크래핑을 하지 않는다 (Google News RSS·환율 API·번역 엔드포인트 모두 공개 무료 엔드포인트 이용, 번역 요청은 0.3초 간격).
3. **결제·계정 생성·외부 연락은 자동화하지 않는다.** 이 파이프라인은 읽기 + 내 채널 발행만 한다.
4. **비밀은 GitHub Secrets 에만.** 토큰·채팅 ID 는 코드·로그·커밋에 남기지 않는다.

## 4. `config.json` 고치기

운영 중 바꾸고 싶은 값은 전부 `config.json` 에 있습니다. (수정 → 커밋 → 다음 실행부터 반영)

| 키 | 뜻 | 기본값 |
|---|---|---|
| `channel.name` / `channel.tagline` | 다이제스트 제목·첫 줄 문구 | ✈️ 일본 여행·항공권·엔화·신상 굿즈 |
| `fx.target_krw_per_100jpy` | **환율 목표가** (100엔당 원). 이 이하이면 강조 표시 | `900` |
| `fx.extra_low_krw_per_100jpy` | 목표가보다 더 싼 "역대급" 구간 기준 | `850` |
| `fx.expensive_at_or_above_krw_per_100jpy` | 비싼 구간 안내 기준 | `1050` |
| `fx.labels.*` | 구간별 안내 문구 (`{target}`, `{gap}`, `{expensive}`, `{rate}` 치환) | — |
| `fx.api_url` / `fx.fallback_api_url` | 환율 API (순서대로 시도) | open.er-api → frankfurter |
| `collection.max_items_per_feed` | 피드당 기본 최대 기사 수 (3~5 권장) | `4` |
| `collection.max_age_days` | 이보다 오래된 기사는 버림 | `21` |
| `collection.section_max_items` | 섹션별 최대 기사 수 합계 — 한 메시지에 들어가는 분량(4 + 2 + 6 = 12건) | — |
| `translation.enabled` | 일본어 제목 한국어 번역 on/off | `true` |
| `translation.providers` | 번역 제공자 순서 (앞에서부터 시도, 모두 실패하면 원문 표시) | `mymemory` → `google_gtx` |
| `translation.timeout_seconds` / `request_interval_seconds` / `max_retries` | 번역 요청 타임아웃·요청 간 간격(초)·재시도 횟수 | `8` / `0.3` / `1` |
| `translation.mymemory_url` / `google_gtx_url` | 무료 번역 엔드포인트 URL (`{q}` 질문, `{sl}` 원어, `{tl}` 번역어) | — |
| `feeds[]` | 수집할 RSS 목록. `id`, `name`, `section`(묶음 제목), `url`, `max_items`, `enabled` | 7개 |
| `feeds[].include_any` | (선택) 제목에 이 중 하나 이상 들어간 기사만 통과 | — |
| `feeds[].exclude_keywords` | (선택) 제목에 이 말이 있으면 제외 | — |
| `templates.include_affiliate_notice` | **제휴 대가성 문구 토글** (기본 `false`) | `false` |
| `templates.affiliate_notice` | 제휴 링크 붙일 때 쓸 대가성 표기 문구 | — |
| `templates.disclaimer` | "조회 시점 기준, 변동 가능" 면책 문구 | — |
| `templates.no_new_items_note` | 새 소식이 없을 때 문구 (발송 모드에서만 발생) | — |
| `telegram.max_message_chars` | 텔레그램 메시지 분할 기준 (Telegram 한도 4096보다 작게) | `3900` |
| `state.enabled` / `state.retention_days` | 발송한 기사 기억(중복 발송 방지) on/off·보관일 | `true` / `14` |

### 피드 추가·교체 예시

```json
{
  "id": "my_new_feed",
  "name": "내가 추가한 피드",
  "section": "🎁 치이카와·피규어·신상 굿즈",
  "url": "https://news.google.com/rss/search?q=…&hl=ja&gl=JP&ceid=JP:ja",
  "max_items": 3,
  "include_any": ["키워드1", "키워드2"],
  "exclude_keywords": ["스팸단어"],
  "enabled": true
}
```

- Google News RSS 는 검색어 뒤에 `when:7d`(최근 7일)·`when:14d` 처럼 기간을 붙일 수 있습니다. (URL 인코딩된 `when%3A7d`)
- 같은 `section` 값을 쓰는 피드들은 한 묶음으로 합쳐지고, **제목이 같은 기사는 한 번만** 나옵니다 (먼저 나온 피드 우선).
- `enabled: false` 로 두면 수집에서 건너뜁니다.
- `exclude_keywords` 는 제목에 그 말이 있으면 통째로 뺍니다 — `onepiece_figure_ja` 처럼 'ワンピース'(옷 원피스) 와 철자가 겹치는 피드는 `ワンピース姿`·`ウマ娘`·`ドレス`·`着こなし` 같은 의상 오탐을 여기서 걸러냅니다.

### 한 메시지(3,900자)에 맞추는 방법

1. 피드별 `max_items` 합계를 11건 내외로 맞추고(`항공권 2+2 · 환율 2 · 치이카와 2+1 · 원피스 1 · 신상 굿즈 1`) `section_max_items` 로 섹션 합계를 묶습니다.
2. 기사는 `번호. 제목 링크 · 출처` 한 줄로, 환율·면책·수집 메타도 줄바꿈을 줄여 압축합니다.
3. 그래도 그날 URL 이 길어 3,900자를 넘으면 `trim_sections_to_single_message()` 가 **기사가 가장 많은 섹션 → 그 안에서 기사가 가장 많은 피드의 마지막 기사**를 하나씩 덜어냅니다(피드가 통째로 사라지지 않게).
4. 일본어 제목 번역은 렌더링 전에 1번만 하고 `Article.display_title` 에 담아 마크다운·HTML 에 같이 씁니다. 실패하면 `display_title` 이 비어 원문이 그대로 나갑니다.

## 5. 로컬에서 돌려보기

```bash
# 1) 드라이런 (기본값 · 네트워크의 환율·RSS만 읽고, 텔레그램은 절대 보내지 않음)
python3 collector.py --dry-run
#    → output/sample_digest.md 생성 + 다이제스트 전체를 표준출력으로

# 2) 텔레그램 실제 발송 (로컬에서 테스트할 때만 — 토큰을 환경변수로 잠깐 넘김)
TELEGRAM_BOT_TOKEN='...' TELEGRAM_CHAT_ID='@my_channel' python3 collector.py --send
```

- 종료 코드: `0` 성공 · `1` 수집 실패로 다이제스트 불가 · `2` `--send` 인데 텔레그램 환경변수 없음 · `3` 텔레그램 발송 실패
- 드라이런은 `state/sent_links.json` 을 **읽지도 쓰지도 않습니다** (샘플이 항상 오늘 전체 소식을 보여 줌).
- `--output 경로` 로 저장 위치를 바꿀 수 있습니다.

## 6. GitHub Actions 동작

- **예약**: `30 23 * * *` (UTC) = 08:30 KST 아침 편, `30 11 * * *` (UTC) = 20:30 KST 저녁 편 → `collector.py --send`
- **수동**: Actions 탭 → `Daily Japan Curation Digest` → **Run workflow** (`dry_run` 체크 시 발송 없이 Artifact 만 생성)
- **Secrets**: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (저장소 Settings → Secrets and variables → Actions)
- **중복 방지 상태**: `actions/cache` 로 `state/` 폴더를 실행 간에 보관 → 저녁 편에서는 아침 편에 보낸 기사가 빠지고, 새 소식이 없으면 환율만 담아 짧게 발송
- **결과물**: 매 실행마다 `digest-<run_number>` Artifact (7일 보관) — 발송 실패 시에도 남아서 디버깅에 유용
- 예약 cron 은 GitHub 사정으로 1~15분 늦게 시작될 수 있습니다 (정상).

## 7. 수익화(제휴 링크) 로드맵

| 단계 | 내용 | 비용 | 필요한 일 |
|---|---|---|---|
| **Phase 0 (지금)** | 0원으로 채널 운영 · 반응 보기 · 주제/비율/문구 다듬기 | 0원 | 3단계 체크리스트 완료 |
| **Phase 1** | 제휴 프로그램 가입 (쿠팡파트너스, 트립닷컴·아고다·Booking.com·마이리얼트립 등 여행 어필리에이트, 알리익스프레스 등) | 0원 (심사·가입 무료) | 본인 명의 계정 가입·심사 |
| **Phase 2** | 링크에 제휴 파라미터 붙이기 + 대가성 표기 ON | 0원 | 아래 3가지 |
| **Phase 3** | 스레드·블로그 교차 발행, 스폰서십, 유료 채널 등으로 확장 | 0원~ | 반응 데이터 보고 결정 |

**Phase 2 때 할 일 (미리 설계해 둔 확장 지점)**
1. `config.json` → `"include_affiliate_notice": true` 로 바꾸면 다이제스트 하단에 `affiliate_notice` 문구가 자동으로 들어갑니다.
2. `collector.py` 의 `build_blocks()` 안에서 기사 링크(`art.url`)를 출력하기 직전에 제휴 링크로 바꾸는 함수 하나를 끼워 넣으면 됩니다.
   예: 항공권·호텔 검색 링크(예약 검색어 + 제휴 파라미터)로 치환하는 `apply_affiliate(url, article) -> url` 훅. (현재 MVP 에는 비활성 상태로 미포함)
3. 텔레그램 채널 **설명(About)** 에도 대가성 표기 한 줄을 고정해 두면, 메시지가 전달·캡처돼도 표시가 유지됩니다.
4. 링크 클릭·채널 구독자 수는 Telegram 채널 통계 / 제휴 대시보드로 확인합니다. (별도 유료 분석 도구 불필요)

> 제휴 링크를 붙이기 **전에** 표기 문구를 켜는 것이 순서입니다. (표기 없는 제휴 링크 = 법 위반 소지)

## 8. 법적·운영 주의사항 체크리스트

### 저작권
- [x] 기사 **본문을 복사하지 않는다** — 제목 · 출처 · 원문 링크만 정리 (현재 코드가 이 원칙대로 동작)
- [x] 제목조차 그대로 쓰기 찜찜하면 `collector.py` 에서 한 줄 요약(직접 작성)으로 바꿔 표시 가능
- [ ] 나중에 요약 기능을 붙이더라도 **원문의 표현을 그대로 옮기지 말 것** (사실만 짧게, 출처 링크 필수)
- [ ] 이미지·영상·상품 사진을 다이제스트에 직접 첨부하지 않는다 (링크만)
- [ ] 출처(언론사·사이트) 이름을 항상 함께 표기한다

### 표시·광고 (제휴 수익이 생기는 순간부터)
- [ ] 제휴 링크를 쓰는 글에는 **경제적 이해관계(대가성) 표기** — `include_affiliate_notice: true` + `affiliate_notice` 문구 검토
- [ ] 표기는 소비자가 **알기 쉬운 위치**(본문 하단 + 채널 설명)에, 다른 문구에 묻히지 않게
- [ ] "최저가·1위" 같은 단정 표현은 근거 없이 쓰지 않는다 (가격은 조회 시점 기준임을 명시)
- [ ] 광고성 게시물에는 광고 표시(예: `#광고`, `#제휴`)를 붙일지 검토

### 정보 정확성·면책
- [x] 환율·항공권·상품 정보에 **"조회 시점 기준, 실제 가격·재고·조건은 변동될 수 있음"** 면책 문구 기본 포함
- [x] 환율은 무료 공개 API 값이며 실제 환전·카드 결제 고시환율과 다를 수 있음 — 다이제스트에 "환율 고지 시각·출처"를 함께 표기
- [x] 투자·환전 조언이 아니라 참고 정보임을 전제로 문구를 작성

### 서비스 약관·스팸
- [x] 텔레그램 Bot API 는 공식 API 사용, 봇은 본인 채널의 관리자로만 동작 (다른 사람에게 DM 발송 안 함)
- [x] 환율 API·RSS 는 공개 엔드포인트를 **하루 2회, 낮은 빈도**로만 호출 (`User-Agent` 명시)
- [ ] Google News RSS 는 비공식 검색 피드이므로 언제든 형식이 바뀌거나 막힐 수 있음 → 다른 공개 RSS 로 교체 가능하게 `config.json` 에서 관리
- [ ] 텔레그램 채널 스팸 신고를 피하려면 발송 빈도(하루 2회)·광고 비율을 과도하게 올리지 않는다

### 보안·개인정보
- [x] `TELEGRAM_BOT_TOKEN` · `TELEGRAM_CHAT_ID` 는 **GitHub Secrets 에만** 저장 (코드·로그·채팅 금지)
- [x] 코드는 토큰을 로그에 찍지 않음 (오류 메시지에도 토큰이 들어가지 않게 처리)
- [ ] 토큰이 새면 `@BotFather` → `/revoke` 로 즉시 재발급 → GitHub Secret 갱신
- [ ] 저장소는 **Private** 유지

## 9. 문제 해결

| 증상 | 원인·해결 |
|---|---|
| `--send 에는 TELEGRAM_BOT_TOKEN 과 TELEGRAM_CHAT_ID …` (코드 2) | GitHub Secrets 이름 오타 / 미등록 |
| `텔레그램 발송 실패 (HTTP 403)` | 봇이 채널 관리자가 아니거나 "메시지 게시" 권한 꺼짐 |
| `HTTP 400 … chat not found` | `TELEGRAM_CHAT_ID` 값 오류 (`@채널아이디` 또는 `-100…`) |
| `HTTP 429` | 텔레그램 속도 제한 — 코드가 `retry_after` 만큼 기다렸다 재시도 (자동) |
| 특정 피드만 실패 (`⚠️ 수집 실패 — …`) | 그 피드만 건너뛰고 나머지로 발행. 다이제스트 하단 `수집 메타` 에 원인이 찍힘. Google News 검색어(`when:7d`)를 바꾸거나 `enabled:false` |
| 환율 실패 | 폴백 API(`frankfurter.dev`)로 자동 재시도, 둘 다 실패하면 "환율 정보를 불러오지 못함" 문구와 함께 뉴스만 발행 |
| 새 소식이 안 보임 | 저녁 편에서 이미 아침에 보낸 기사는 `state` 로 걸러짐 (`state.enabled:false` 로 끌 수 있음) |
| 일본어 제목이 번역되지 않고 그대로 나옴 | 무료 번역 엔드포인트 실패·하루 한도 소진 — 다음 제공자(`google_gtx`)로 자동 폴백, 둘 다 실패하면 원문 유지. 로그 `[번역] … 실패` 확인 |
| 다이제스트 기사 수가 평소보다 적음 | 한 메시지 3,900자에 맞추려고 `trim_sections_to_single_message()` 가 뒤쪽 기사를 덜어낸 것. 로그 `[분량] … 덜었어요` 확인 |
| 워크플로우가 Actions 목록에 없음 | 저장소 Actions 탭에서 워크플로우 활성화 클릭 |

## 10. 라이선스·출처

- 이 저장소의 코드는 개인 운영용 MVP 입니다.
- 환율 데이터: [ExchangeRate-API](https://www.exchangerate-api.com) (무료 open access) · 폴백 [Frankfurter](https://frankfurter.dev) (ECB 기준 환율)
- 뉴스·굿즈 소식: Google News RSS (각 기사의 저작권은 해당 언론사·작성자에게 있음, 링크로만 연결)
