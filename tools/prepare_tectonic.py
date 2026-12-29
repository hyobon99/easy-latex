"""Acquire one pinned native Tectonic binary. No system-wide installation."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tarfile
import zipfile
import tempfile
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = '0.17.0'
ASSETS = json.loads((HERE / f'tectonic-{VERSION}.json').read_text('utf-8'))
MACH_CPU = {'arm64': 0x0100000C, 'x86_64': 0x01000007}


def valid_archive(path: Path, asset: dict) -> bool:
    if not path.is_file() or path.stat().st_size != asset['size']:
        return False
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest() == asset['sha256']


def acquire(asset: dict, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / asset['filename']
    if valid_archive(target, asset):
        return target
    print('Downloading', asset['filename'], flush=True)
    try:
        with tempfile.TemporaryDirectory(dir=directory) as staging:
            tmp = Path(staging) / 'release.part'
            req = Request(asset['url'], headers={'User-Agent': 'easy-latex-build/3.0'})
            with urlopen(req, timeout=90) as src, tmp.open('wb') as dst:
                remaining = asset['size']
                while chunk := src.read(1024 * 512):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ValueError('Unexpected Tectonic archive length')
                    dst.write(chunk)
            if not valid_archive(tmp, asset):
                raise ValueError('Tectonic release hash or file size mismatch')
            os.replace(tmp, target)
    except Exception as exc:
        raise RuntimeError(
            f'Tectonic 다운로드 또는 검증에 실패했습니다. {exc}\n'
            f'공식 파일을 직접 받은 뒤 {target}에 두고 다시 실행할 수 있습니다.\n'
            f'{asset["url"]}\nSHA-256 {asset["sha256"]}') from exc
    return target


def read_executable(path: Path, arch: str) -> bytes:
    if arch not in ASSETS or not valid_archive(path, ASSETS[arch]):
        raise ValueError('Tectonic archive verification failed')
    if arch=='windows-x64':
        with zipfile.ZipFile(path) as z:
            item=z.getinfo('tectonic.exe')
            if not 256<=item.file_size<=200*1024**2:
                raise ValueError('Invalid Windows executable size')
            data=z.read(item)
        offset=struct.unpack_from('<I',data,0x3c)[0]
        if data[:2]!=b'MZ' or data[offset:offset+6]!=b'PE\0\0\x64\x86':
            raise ValueError('Expected x64 PE executable')
        return data
    with tarfile.open(path, 'r:gz') as tf:
        binaries = [i for i in tf if i.name in ('tectonic', './tectonic') and i.isfile()]
        if len(binaries) != 1 or not 12 <= binaries[0].size < 150 * 1024**2:
            raise ValueError('Expected one Tectonic binary')
        with tf.extractfile(binaries[0]) as src:
            data = src.read()
    if struct.unpack_from('<II', data) != (0xFEEDFACF, MACH_CPU[arch]):
        raise ValueError(f'Expected a native {arch} Mach-O file')
    return data


def prepare(arch=None) -> Path:
    windows=sys.platform=='win32' and platform.machine().lower() in ('amd64','x86_64')
    local='windows-x64' if windows else platform.machine() if sys.platform=='darwin' else None
    arch=arch or local
    if arch not in ASSETS or arch!=local:
        raise SystemExit('Run natively on Windows x64 or macOS arm64/x86_64.')
    folder = ROOT / '.build'
    archive = acquire(ASSETS[arch], folder / 'downloads')
    binary = read_executable(archive, arch)
    target = folder / 'bin' / ('tectonic.exe' if windows else 'tectonic')
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        native = Path(staging) / target.name
        native.write_bytes(binary)
        native.chmod(0o755)
        result = subprocess.run([str(native), '--version'], check=True, capture_output=True,
                                text=True, timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if VERSION not in result.stdout + result.stderr:
            raise ValueError('Expected Tectonic ' + VERSION)
        os.replace(native, target)
    print('Tectonic', VERSION, arch, 'verified', flush=True)
    return target


if __name__ == '__main__':
    prepare()
