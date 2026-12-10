"""Preparation only. Runtime always uses the vendored files."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1] / 'calendar_app/static/vendor'
ASSETS = {
    'bootstrap.min.css': 'https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/css/bootstrap.min.css',
    'bootstrap.bundle.min.js': 'https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/js/bootstrap.bundle.min.js',
    'bootstrap.LICENSE': 'https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/LICENSE',
    'vue.global.prod.js': 'https://cdn.jsdelivr.net/npm/vue@3.0.11/dist/vue.global.prod.js',
    'vue.LICENSE': 'https://cdn.jsdelivr.net/npm/vue@3.0.11/LICENSE',
    'axios.min.js': 'https://cdn.jsdelivr.net/npm/axios@1.13.2/dist/axios.min.js',
    'axios.LICENSE': 'https://cdn.jsdelivr.net/npm/axios@1.13.2/LICENSE',
}


def fetch(item):
    name, url = item
    data = urlopen(url, timeout=60).read()
    # Avoid a developer-tools source-map request to a non-vendored asset.
    if name.endswith(('.js', '.css')):
        import re
        data = re.sub(rb'(?m)^//# sourceMappingURL=.*$', b'', data)
        data = re.sub(rb'/\*# sourceMappingURL=.*?\*/', b'', data)
    (ROOT / name).write_bytes(data)
    return name, dict(source=url, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))


if __name__ == '__main__':
    ROOT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=5) as pool:
        manifest = dict(pool.map(fetch, ASSETS.items()))
    (ROOT / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print('Downloaded and hashed', len(manifest), 'local assets')
