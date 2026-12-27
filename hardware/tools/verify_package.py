"""Check published asset integrity using only the Python standard library."""
from pathlib import Path
import hashlib
import json
import shutil
import struct
import subprocess
import zipfile


def main():
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    report = json.loads((root / 'verification/mesh_report.json').read_text(encoding='utf-8'))
    checks = {item['path']: item for item in report['results']}
    paths = set()
    stl_count = cad_count = 0
    crc_unavailable = set()
    for item in manifest['assets']:
        relative = Path(item['path'])
        if relative.is_absolute() or '..' in relative.parts or item['path'] in paths:
            raise ValueError('Invalid or repeated asset path: ' + item['path'])
        paths.add(item['path'])
        path = root / relative
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if len(raw) != item['bytes'] or digest != item['sha256']:
            raise ValueError('Asset differs from manifest: ' + item['path'])
        if path.suffix == '.stl':
            stl_count += 1
            if len(raw) < 84:
                raise ValueError('Truncated STL: ' + item['path'])
            triangles = struct.unpack_from('<I', raw, 80)[0]
            if len(raw) != 84 + 50 * triangles:
                raise ValueError('Invalid binary STL length: ' + item['path'])
            check = checks[item['path']]
            if not check['pass'] or check['sha256'] != digest or check['triangles'] != triangles:
                raise ValueError('Mesh report differs from asset: ' + item['path'])
        elif path.suffix == '.f3d':
            cad_count += 1
            with zipfile.ZipFile(path) as archive:
                if not archive.infolist() or any(entry.header_offset >= len(raw) for entry in archive.infolist()):
                    raise ValueError('Invalid F3D directory: ' + item['path'])
                try:
                    if archive.testzip() is not None:
                        raise ValueError('Corrupt F3D archive: ' + item['path'])
                except NotImplementedError:
                    tar = shutil.which('tar')
                    if tar:
                        result = subprocess.run([tar, '-xOf', str(path)], stdout=subprocess.DEVNULL,
                                                stderr=subprocess.PIPE, timeout=60)
                        if result.returncode:
                            raise ValueError('Native archive check failed: ' + item['path'])
                    else:
                        crc_unavailable.update(entry.compress_type for entry in archive.infolist()
                                               if entry.compress_type not in (0, 8, 12, 14))
    actual = {p.relative_to(root).as_posix() for folder in ('stl', 'cad', 'images')
              for p in (root / folder).rglob('*') if p.is_file() and p.suffix != '.md'}
    if paths != actual:
        raise ValueError('Manifest does not cover exactly the published assets')
    if stl_count != 32 or cad_count != 4 or len(checks) != 32 or report['status'] != 'PASS':
        raise ValueError('Unexpected part count or failed mesh report')
    if manifest['physical_printed_parts'] != 32 or manifest['stl_files'] != stl_count:
        raise ValueError('Part quantity differs from manifest')
    print(f'PASS: {stl_count} STL, {cad_count} F3D, {len(paths)} asset hashes; mesh report matches.')
    if crc_unavailable:
        print(f'F3D hashes and ZIP directories verified; this Python cannot run CRC for compression methods {sorted(crc_unavailable)}.')
    print('This integrity check does not rerun geometric topology, slicing, or physical tests.')


if __name__ == '__main__':
    main()
