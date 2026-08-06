"""Batch compile all programs in data/source/."""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# Absolute path to project root
PROJECT_ROOT = Path(os.path.abspath(__file__)).parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "packages" / "ade"))

from compiler.compiler import compile_document

src_dir = PROJECT_ROOT / "packages" / "ade" / "data" / "source"
major_dirs = sorted(d for d in src_dir.iterdir() if d.is_dir() and (d / '2023.pdf').exists())

results = []
build_time = datetime.now(timezone.utc).isoformat()

for d in major_dirs:
    major = d.name
    pdf_path = d / '2023.pdf'
    result = compile_document(str(pdf_path))
    
    status = 'PASS'
    if result.status == 'BLOCKED':
        errors = [e['code'] for e in result.errors]
        if all(c == 'V0301' for c in errors):
            status = 'WARNING'
        else:
            status = 'FAIL'
    
    courses = result.stats.get('courses', 0)
    modules = result.stats.get('modules', 0)
    error_codes = [e['code'] for e in result.errors] if result.errors else []
    warning_codes = [w['code'] for w in result.warnings] if result.warnings else []
    
    results.append({
        'major': major, 'status': status,
        'courses': courses, 'modules': modules,
        'error_codes': error_codes, 'warning_codes': warning_codes,
        'json_path': result.json_path, 'hash': result.json_hash,
    })
    
    icon = {'PASS': '\u2705', 'WARNING': '\u26a0', 'FAIL': '\u274c'}.get(status, '?')
    print(f'{icon} {major:20s} {courses:3d}c {modules:2d}m  {status}')

passed = sum(1 for r in results if r['status'] == 'PASS')
warn = sum(1 for r in results if r['status'] == 'WARNING')
failed = sum(1 for r in results if r['status'] == 'FAIL')

manifest = {
    'compiler_version': '0.1.0',
    'build_date': build_time,
    'profiles': [
        {'id': 'layout_001', 'version': '1.0.0'},
        {'id': 'layout_002', 'version': '1.0.0'},
        {'id': 'layout_004', 'version': '1.0.0'},
    ],
    'schema_version': '1.0',
    'batch_report': {
        'total': len(results),
        'passed': passed,
        'warning': warn,
        'failed': failed,
    },
    'results': results,
}

manifest_path = PROJECT_ROOT / "packages" / "ade" / "build" / "compiler_build.json"
manifest_path.parent.mkdir(exist_ok=True)
manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

print()
print(f'Total: {len(results)} | Pass: {passed} | Warning: {warn} | Fail: {failed}')
print(f'Manifest: {manifest_path}')
