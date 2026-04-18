# title: fetch_json
# desc: URLからJSONを取得して返す
# tags: http, json
def fetch_json(url: str) -> dict:
    import urllib.request, json
    with urllib.request.urlopen(url) as r:
        return json.loads(r.read())
