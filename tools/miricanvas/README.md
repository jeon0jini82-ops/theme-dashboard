# 미리캔버스 PNG 검수·CSV 생성

```
pip install Pillow
python check.py 원본폴더 --meta meta.csv --out 결과폴더
```

- `meta.csv` 열: `fileName`(확장자 제외), `elementName`, `keywords`(쉼표 구분, 셀 하나에)
- `--sample 받은파일.csv`: 디자인허브에서 내려받은 CSV의 `uniqueId`를 채운다
- 결과: `png/`(크롭·120dpi), `report.txt`, `preview.png`, `upload.csv`. 원본은 그대로 둔다
- 기준: 짧은 변 700px 이상, 긴 변 9800px 이하, 50MB 이하, 투명 배경, tier `Premium`
- 업로드 전 `upload.csv`의 열을 디자인허브 샘플 파일과 한 번 대조한다
