"""Wait for the application endpoints used by the local launcher."""
import argparse
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

parser = argparse.ArgumentParser()
parser.add_argument("url")
parser.add_argument("--post", action="store_true")
parser.add_argument("--timeout", type=int, default=45)
args = parser.parse_args()
opener = build_opener(ProxyHandler({}))
deadline = time.monotonic() + args.timeout
while time.monotonic() < deadline:
    try:
        request = Request(args.url, data=b"{}" if args.post else None,
                          headers={"Content-Type": "application/json"} if args.post else {})
        with opener.open(request, timeout=5) as response:
            if response.status == 200:
                raise SystemExit(0)
    except (OSError, URLError, TimeoutError):
        pass
    time.sleep(0.5)
raise SystemExit(1)
