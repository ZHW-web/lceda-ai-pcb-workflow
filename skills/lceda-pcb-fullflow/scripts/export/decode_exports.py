#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""decode_exports.py <invoke_out.json> [out_dir]
把 export_manufacture.js 的 invoke 输出（stdout 里最后一个 JSON）解码落盘，并做完整性核验。
- Gerber: *.zip -> zipfile.testzip() 必须 None，打印条目与 GTO 大小
- BOM / PickPlace: *.xlsx（若 File.name 无扩展名自动补 .xlsx）
用法： C:/Python314/python.exe decode_exports.py pcb_out.txt ./
"""
import sys, os, json, base64, zipfile

def main():
    src = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else '.'
    s = open(src, encoding='utf-8', errors='replace').read()
    d = json.loads(s[s.index('{'):])
    v = d.get('value') or {}
    for k, label in (('ge', 'gerber'), ('be', 'bom'), ('pe', 'pnp')):
        if k in v: print('ERR', label, v[k])
    jobs = [('g', 'export.bin'), ('b', 'BOM.xlsx'), ('p', 'Pick_Place.xlsx')]
    for key, fallback in jobs:
        g = v.get(key)
        if not g:
            print('MISSING', key); continue
        name = g.get('name') or fallback
        if '.' not in name:
            name += '.xlsx' if key in ('b', 'p') else '.zip'
        blob = base64.b64decode(g['b64'])
        if len(blob) != g['size']:
            print('SIZE MISMATCH', key, len(blob), g['size']); continue
        path = os.path.join(outdir, name)
        open(path, 'wb').write(blob)
        print('saved', path, len(blob))
        if name.endswith('.zip'):
            z = zipfile.ZipFile(path)
            bad = z.testzip()
            print('  zip test:', 'OK' if bad is None else bad, 'entries', len(z.namelist()))
            for i in z.infolist(): print('   ', i.filename, i.file_size)

if __name__ == '__main__':
    main()
