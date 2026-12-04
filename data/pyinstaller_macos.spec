# -*- mode: python ; coding: utf-8 -*-
# macOS app bundle of URH-NG. Run from the repository root (data/macos/build_macos.sh does):
#     cp data/pyinstaller_macos.spec urh.spec
#     pyinstaller --clean --noconfirm --distpath ./pyinstaller --workpath ./urh_build urh.spec
# Produces pyinstaller/URH-NG.app


block_cipher = None

with open('src/urh/version.py') as version_file:
    _version_globals = {}
    exec(version_file.read(), _version_globals)
VERSION = _version_globals['VERSION']


a = Analysis(['src/urh/main.py'],
             pathex=[],
             binaries=[],
             datas=[('src/urh/plugins', 'urh/plugins')],
             hiddenimports=[],
             hookspath=[],
             hooksconfig={},
             runtime_hooks=[],
             excludes=['matplotlib'],
             win_no_prefer_redirects=False,
             win_private_assemblies=False,
             cipher=block_cipher,
             noarchive=False)
pyz = PYZ(a.pure, a.zipped_data,
             cipher=block_cipher)

exe = EXE(pyz,
          a.scripts,
          [],
          exclude_binaries=True,
          name='urh',
          debug=False,
          bootloader_ignore_signals=False,
          strip=False,
          upx=False,
          console=False,
          disable_windowed_traceback=False,
          target_arch=None,
          codesign_identity=None,
          entitlements_file=None , icon='data/icons/appicon.icns')
coll = COLLECT(exe,
               a.binaries,
               a.zipfiles,
               a.datas,
               strip=False,
               upx=False,
               upx_exclude=[],
               name='urh')
app = BUNDLE(coll,
             name='URH-NG.app',
             icon='./data/icons/appicon.icns',
             bundle_identifier='com.penthertz.urh-ng',
             version=VERSION,
             info_plist={
            'NSRequiresAquaSystemAppearance': True,
            'NSMicrophoneUsageDescription': 'URH needs access to your microphone to capture signals via Soundcard.',
            'NSHighResolutionCapable': True,
            'CFBundleDisplayName': 'URH-NG',
            'CFBundleName': 'URH-NG',
            'CFBundleShortVersionString': VERSION,
            'CFBundleVersion': VERSION
            },)
