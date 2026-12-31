"""将同级 hwt 目录内的包写到 index.html，网页本身无需服务。"""
import base64
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.parse import quote
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / 'index.html'
MARK = b'\n<!--PACKS-->'
CHUNK = 1572864
MEDIA = 'https://media.githubusercontent.com/media/afanna/share/main/'


def restore_lfs(path):
    """只补齐从 GitHub ZIP 解压出的指针，保留已下载的包和本地文件。"""
    if path.stat().st_size > 1024:
        return
    pointer = path.read_bytes()
    if not pointer.startswith(b'version https://git-lfs.github.com/spec/v1'):
        return
    if path.is_symlink() or ROOT not in path.resolve().parents:
        raise ValueError('不能在展示目录外还原文件')
    match = re.fullmatch(
        rb'version https://git-lfs.github.com/spec/v1\noid sha256:([0-9a-f]{64})\nsize (\d+)',
        pointer.replace(b'\r\n', b'\n').strip())
    if not match:
        raise ValueError(f'{path.name} 的下载指针无效，请重新下载 ZIP')
    digest, length = match[1].decode(), int(match[2])
    url = MEDIA + quote(path.relative_to(ROOT).as_posix())
    for attempt in range(3):
        print(f'正在下载 {path.name}（{length / 1048576:.1f} MiB，第 {attempt+1} 次）', flush=True)
        temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            sha = hashlib.sha256()
            with temp, urlopen(url, timeout=90) as response:
                while chunk := response.read(CHUNK):
                    if temp.tell() + len(chunk) > length:
                        raise ValueError('文件大小超出记录')
                    sha.update(chunk)
                    temp.write(chunk)
                if temp.tell() != length or sha.hexdigest() != digest:
                    raise ValueError('文件大小或 SHA-256 校验失败')
            if path.stat().st_size != len(pointer) or path.read_bytes() != pointer:
                raise ValueError('下载期间本地文件有变动，已保留本地文件')
            os.replace(temp.name, path)
            return
        except (OSError, HTTPException, ValueError) as error:
            if attempt == 2:
                raise ValueError(f'{path.name} 未能还原（{error}）。请检查网络或下载最新 ZIP 后重试，已下载的文件可继续使用。') from error
            time.sleep(2 ** attempt)
        finally:
            Path(temp.name).unlink(missing_ok=True)


def update():
    folder = ROOT / 'hwt'
    folder.mkdir(exist_ok=True)
    files = sorted((p for p in folder.rglob('*') if p.suffix.lower()=='.hwt' and p.is_file()
                    and not p.is_symlink() and folder.resolve() in p.resolve().parents),
                   key=lambda p: str(p.relative_to(folder)).casefold())
    info = []
    restore_lfs(INDEX)
    for p in files:
        restore_lfs(p)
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
    try:
        update()
        os.startfile(INDEX)
    except (OSError, ValueError) as error:
        sys.exit(f'预览未启动。{error}')
