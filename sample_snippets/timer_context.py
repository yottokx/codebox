# title: timer_context
# desc: コードブロックの実行時間を計測するコンテキストマネージャ
# tags: utility, perf
def timer_context():
    import time, contextlib
    @contextlib.contextmanager
    def _timer():
        t = time.perf_counter()
        yield
        print(f'Elapsed: {time.perf_counter() - t:.4f}s')
    return _timer()
