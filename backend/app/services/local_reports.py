"""Generated local reports: filenames only, never arbitrary filesystem access."""
from pathlib import Path
ROOT=Path.home()/'Library/Application Support/JOVADO/runtime/reports'
KINDS={'daily-closing':'Daily Closing PDF','gcd-monthly':'GCD Monthly Performance','delivery-radar':'Delivery Rotation & Radar'}

def report_catalog():
    rows=[]
    for kind,title in KINDS.items():
        directory=ROOT/kind
        if not directory.exists():continue
        for path in directory.iterdir():
            if not path.is_symlink() and path.is_file() and path.suffix.lower() in ('.pdf','.csv','.png') and not path.name.startswith('preview-'):
                rows.append({'kind':kind,'title':title,'filename':path.name,'bytes':path.stat().st_size,'updated_at':path.stat().st_mtime,'url':f'/api/notifications/reports/{kind}/{path.name}'})
    return sorted(rows,key=lambda r:(-r['updated_at'],r['filename']))


def report_file(kind,filename):
    if kind not in KINDS or Path(filename).name!=filename or filename.startswith('.') or Path(filename).suffix.lower() not in ('.pdf','.csv','.png'):
        raise ValueError('Unknown report')
    root=(ROOT/kind).resolve();path=(root/filename).resolve()
    if path.parent!=root or not path.is_file():raise FileNotFoundError('Report not prepared yet')
    return path
