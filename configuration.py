import os
import re
from pathlib import Path

def load_environment(path):
    path = Path(path)
    if not path.is_file():
        return
    for index, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        key = key.strip()
        if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"Invalid environment assignment at line {index}")
        value = value.strip()
        if value[:1] in ("'", '"'):
            if len(value) < 2 or value[-1] != value[0]:
                raise ValueError(f"Unclosed quote at line {index}")
            value = value[1:-1]
        os.environ.setdefault(key, value)

import json

VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

def expand_environment(value):
    if isinstance(value, dict):
        return {key: expand_environment(item) for key, item in value.items()}
    if isinstance(value, list):
        return [expand_environment(item) for item in value]
    if not isinstance(value, str):
        return value
    def replace(match):
        key = match.group(1)
        if not os.environ.get(key):
            raise ValueError(f"Required environment variable is empty: {key}")
        return os.environ[key]
    return VARIABLE.sub(replace, value)

def load_json(path):
    path = Path(path)
    load_environment(path.with_name(".env"))
    return expand_environment(json.loads(path.read_text(encoding="utf-8")))
