# 어도비 스톡 SVG 검수

제출 전에 벡터(SVG) 규격과 메타데이터를 확인한다. Python 3.10 이상이면 추가 설치가 없다.

```bash
python check.py 원본폴더 --meta meta.csv
python check.py 원본폴더 --meta meta.csv --resize   # 15MP 미달 파일은 크기를 키운 사본을 검수
python -m unittest test_check                       # 테스트
```

`meta.csv` 예시 (Category는 어도비 카테고리 번호):

```csv
Filename,Title,Keywords,Category
hahoe_mask.svg,Korean hahoe mask front view,"hahoe mask, korean mask, korea",
```

결과는 `원본폴더/검수결과/`(`--out`으로 변경)에 생긴다.

| 파일 | 내용 |
|---|---|
| `report.txt` | 파일별 통과/불가, 오류와 확인 사항, 앞 10개 키워드 |
| `upload.csv` | 통과 파일의 메타데이터 (`--meta`를 준 경우) |
| `svg/` | `--resize` 사본. **업로드는 이 폴더의 파일로 한다** |
| `preview/` | 흰 배경 미리보기 PNG (Chrome/Edge가 있을 때) |

## 검사 항목

- 불가: 15~65MP 밖, 45MB 초과, 시작점 (0,0) 아님, 내장 래스터, 외부 링크, 텍스트, 필터, script, CMYK/ICC,
  파일명 30자·제목 70자·키워드 50개 초과, 제목 쉼표, 키워드 중복, 금지어, meta 행 누락
- 확인: 레이어 이름 없음, 선(stroke), 숨은 오브젝트, 마스크/패턴, 권장 픽셀 범위 밖

금지어는 `check.py`의 `BANNED`에 예시만 있다. `--banned 목록.txt`(한 줄에 하나)로 추가한다.

## 자동으로 판정하지 않는 것

유사 콘텐츠(반려의 주원인), 그림 품질, IP, 업로드 화면의 "생성형 AI 사용" 체크.
