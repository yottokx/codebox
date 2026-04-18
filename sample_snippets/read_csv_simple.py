# title: read_csv_simple
# desc: CSVファイルを辞書のリストとして読み込む
# tags: csv, io
def read_csv_simple(path: str) -> list[dict]:
    import csv
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))
