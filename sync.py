"""将同级 hwt 目录内的包写到 index.html，网页本身无需服务。"""
import base64
import json
import os
from pathlib import Path
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / 'index.html'
MARK = b'\n<!--PACKS-->'
CHUNK = 1572864


def update():
    folder = ROOT / 'hwt'
    folder.mkdir(exist_ok=True)
    files = sorted((p for p in folder.rglob('*') if p.suffix.lower()=='.hwt' and p.is_file()
                    and not p.is_symlink() and folder.resolve() in p.resolve().parents),
                   key=lambda p: str(p.relative_to(folder)).casefold())
    info = []
    for p in files:
        if not zipfile.is_zipfile(p):
            raise ValueError(f'主题包不完整，请检查 {p.name}')
        info.append(dict(name=p.stem, size=p.stat().st_size))
    with INDEX.open('rb') as f:
        start, sep, _ = f.read(4 * 1024**2).partition(MARK)
    if not sep or not start.rstrip().endswith(b'</script>'):
        raise ValueError('未找到预览程序模板，未覆盖 index.html')
    manifest = json.dumps(info, ensure_ascii=True).replace('<', r'\u003c')
    out = tempfile.NamedTemporaryFile(dir=ROOT, delete=False)
    try:
        with out:
            out.write(start + MARK + b'\n<script type="application/json" id="packs">')
            out.write(manifest.encode() + b'</script>\n')
            for i, path in enumerate(files):
                print(f'{i+1}/{len(files)}  {path.name}', flush=True)
                with path.open('rb') as f:
                    while chunk := f.read(CHUNK):
                        out.write(f'<script type="application/octet-stream" data-part="{i}">'.encode())
                        out.write(base64.b64encode(chunk))
                        out.write(b'</script>\n')
                    if f.tell()!=info[i]['size']:
                        raise ValueError(f'{path.name} 已更改，请重新打开')
            out.write(b'</body></html>')
        os.replace(out.name,INDEX)
    finally:
        Path(out.name).unlink(missing_ok=True)


if __name__=='__main__':
    update()
    os.startfile(INDEX)
