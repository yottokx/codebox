# title: flatten_list
# desc: ネストされたリストを平坦化する
# tags: list, utility
def flatten_list(nested: list) -> list:
    result = []
    for item in nested:
        if isinstance(item, list):
            result.extend(flatten_list(item))
        else:
            result.append(item)
    return result
