"""Native application version resources. These functions do not sign or publish a release."""
from __future__ import annotations
from pathlib import Path
import plistlib
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'editor'))
from version import APP_NAME,VERSION,NATIVE_VERSION

COPYRIGHT='Copyright (c) 2026 easy latex contributors'
IDENTIFIER='org.easylatex.desktop'


def mac_properties():
    return {'CFBundleShortVersionString':NATIVE_VERSION,
            'CFBundleVersion':NATIVE_VERSION,
            'CFBundleDisplayName':APP_NAME,
            'CFBundleDevelopmentRegion':'en',
            'CFBundleLocalizations':['en','ja','zh-Hans','ko'],
            'CFBundleName':APP_NAME,
            'CFBundleIdentifier':IDENTIFIER,
            'LSMinimumSystemVersion':'13.0',
            'NSHighResolutionCapable':True,
            'NSHumanReadableCopyright':COPYRIGHT,
            'EasyLatexVersion':VERSION}


def update_macos(app):
    path=Path(app)/'Contents/Info.plist'
    obj=plistlib.loads(path.read_bytes())
    if obj.get('CFBundleExecutable')!=APP_NAME or obj.get('CFBundlePackageType')!='APPL':
        raise ValueError('Unexpected application bundle')
    obj.update(mac_properties())
    path.write_bytes(plistlib.dumps(obj))


def windows_version(path):
    ver=tuple(int(x) for x in NATIVE_VERSION.split('.'))+(0,)
    parts={'CompanyName':'easy latex contributors','FileDescription':APP_NAME,
           'FileVersion':VERSION,'InternalName':APP_NAME,'LegalCopyright':COPYRIGHT,
           'OriginalFilename':APP_NAME+'.exe','ProductName':APP_NAME,'ProductVersion':VERSION}
    values=',\n'.join(f'      StringStruct({k!r}, {v!r})' for k,v in parts.items())
    path.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={ver}, prodvers={ver}, mask=0x3f,
                    flags={2 if '-' in VERSION else 0}, OS=0x40004, fileType=1, subtype=0, date=(0,0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
{values}
    ])]),
    VarFileInfo([VarStruct('Translation', [1033,1200])])
  ]
)
""",encoding='utf8')
    return path
