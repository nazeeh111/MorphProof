"""Drive the original application under a profiler accepting a script path."""

import base64
import hashlib
import json
from pathlib import Path

from decode import read


def main():
    requests = json.loads(Path(__file__).with_name("probe.json").read_bytes())
    images = [base64.b64decode(item["args"][0]["$bytes"]) for item in requests]
    for image in images:
        w, h, channels, pixels = read(image)
        print(w, h, channels, hashlib.sha256(pixels).hexdigest())


if __name__ == "__main__":
    main()
