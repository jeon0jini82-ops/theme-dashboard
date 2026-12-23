# 사도될까? 비교·랭킹 쇼츠 생성기

상품 2~3개를 적은 JSON 하나로 세로 MP4(1080×1920), 설명란, 고정 댓글을 만듭니다.

## 준비

- Python 3.9 이상, `pip install pillow`
- ffmpeg (PATH에 등록)
- 첫 실행 때 Noto Sans KR 폰트(OFL)를 내려받습니다.

## 실행

```
python make_short.py sample.json --out output
```

`output/`에 `short.mp4`, `description.txt`, `pinned_comment.txt`, `audio_license.txt`, `preview.png`가 생깁니다.

## 입력(JSON)

| 키 | 내용 |
|---|---|
| `hook` | 첫 화면 질문 |
| `checked_date` | 가격을 확인한 날짜 |
| `products` | 2~3개. `name`, `price`, `pros`(1~3), `cons`(1~2), `link`(파트너스 링크), `image`(선택, JSON 기준 상대 경로) |
| `checklist` | 선택. `checklist` 레이아웃에서 최대 4개 |
| `verdict` | 마지막 "이런 분께 추천" 문장 |
| `layout` | 선택. `ranking`(JSON 순서가 순위), `compare`, `checklist`, `place`(용도·자리별, 순위 없음). 없으면 앞의 3종 중에서 정해짐 |
| `cautions`, `cautions_title` | 선택. 결론 앞 주의점 화면(5초, 최대 4개) |
| `keywords` | 선택. 설명란 둘째 줄 검색 키워드 |
| `products[].badge`, `spot`, `option_note` | 선택. `place` 화면 라벨 / 이미지 대신 창문 그림(`gap`·`all`·`glass`) / 옵션 안내 |
| `ai_person` | AI 가상인물이 추천하는 영상이면 `true` → `[가상인물 포함]` 병기 |

`sample.json`의 상품과 링크는 가짜 예시입니다. 그대로 올리지 마세요.

## 자동으로 들어가는 것

- 대가성 문구: 영상 모든 화면 상단, 설명란 첫 줄, 고정 댓글 첫 줄
- 배경음: 코드로 합성(외부 음원 없음). 다른 음원은 `--music 파일 --music-license "출처·조건"`
- 체험담·과장 표현과 제외 카테고리 일부를 막습니다. 전부 걸러내지는 못하므로 직접 읽고 올리세요.

## 업로드할 때 직접 할 일

- YouTube '유료 프로모션 포함' 체크
- 고정 댓글 붙여넣고 고정
- 상품 이미지는 쿠팡 상품 상세 이미지만 사용. 타인 후기 사진, 로고 편집은 금지

## 모션그래픽 버전 (HyperFrames)

같은 JSON으로 움직이는 화면의 영상을 만듭니다. Node.js 22.19 이상, ffmpeg, Chrome이 필요합니다.

```
npm install
python motion.py products.json --out output/motion
```

[HyperFrames](https://github.com/heygen-com/hyperframes)(Apache-2.0)와 GSAP(자체 무료 라이선스)를 씁니다. 원격 통계 전송은 끄고 실행합니다.

- 음원 교체: `--music 파일 --music-license "출처·조건"` (음원이 영상보다 짧으면 뒤는 무음이 됩니다)
- 대가성 고지: 기본은 모든 화면. `"disclosure_mode": "end"`는 마지막 화면에만 표시하며 `title`이 `[광고]`로 시작해야 합니다. 업로드 제목에 `title.txt`를 그대로 쓰세요.
- 마스코트(정지형): `"mascot": "폴더"`(JSON 기준 경로)에 `check-cat-01-thinking/02-compare/03-caution/04-ok-rgba.png` 4장을 두면 후크·상품·주의점·결론 화면에 얹습니다. 모션그래픽 버전에만 적용됩니다.
