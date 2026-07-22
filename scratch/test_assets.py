import urllib.request
import re

url = 'http://127.0.0.1:8000/'
try:
    with urllib.request.urlopen(url) as resp:
        html = resp.read().decode('utf-8')
    srcs = re.findall(r'(?:src|href)="([^"]+)"', html)
    print(f"Found {len(srcs)} resources:")
    for s in srcs:
        if s.startswith('/'):
            target = 'http://127.0.0.1:8000' + s
            try:
                with urllib.request.urlopen(target) as r:
                    print(f"  200 OK: {s}")
            except Exception as e:
                print(f"  FAILED ({e}): {s}")
except Exception as e:
    print(f"Server error: {e}")
