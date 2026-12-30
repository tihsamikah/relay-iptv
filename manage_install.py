# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-user upgrades and recovery. Never run these operations as root."""
import argparse,hashlib,json
from contextlib import closing
import os,shutil,sqlite3,subprocess,tempfile,time
from pathlib import Path
from release import HERE,VERSION

SHARE=Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')
ROOT=SHARE/'relay-iptv'
DESKTOP='io.local.RelayIPTV.desktop'
MENU=SHARE/'applications'/DESKTOP
LOGIN=Path(os.getenv('XDG_CONFIG_HOME') or Path.home()/'.config')/'autostart'/DESKTOP
MARK=ROOT/'.installed-version'
ASSETS=('video.so','style.css','relay.svg','README.md','CHANGELOG.md','HELP.md',
        'LICENSE','ARCHITECTURE.md','CONTRIBUTING.md','DATABASE.md','DEVELOPMENT.md','SECURITY.md')


def verify(folder):
    for path in folder.glob('*.db'):
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            if db.execute('pragma quick_check').fetchall()!=[('ok',)]:raise ValueError('Database integrity check failed')


def fingerprints(folder):
    files=[*folder.glob('*.db'),folder/'version',*(folder/'app').glob('*')]
    result={}
    for path in files:
        if path.is_file() and not path.is_symlink():
            with path.open('rb') as f:result[str(path.relative_to(folder))]=hashlib.file_digest(f,'sha256').hexdigest()
    return result


def snapshot(include_app=True):
    """Create a verified rollback directory using SQLite backups of the local databases."""
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    folder=Path(tempfile.mkdtemp(prefix='rollback-'+time.strftime('%Y%m%d-%H%M%S-'),dir=ROOT))
    if include_app and (ROOT/'app'/'relay.py').is_file():
        shutil.copytree(ROOT/'app',folder/'app',symlinks=True,ignore=shutil.ignore_patterns('__pycache__'))
    for path in ROOT.glob('*.db'):
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db,closing(sqlite3.connect(folder/path.name)) as out:
            db.backup(out)
    verify(folder)
    (folder/'version').write_text(MARK.read_text() if MARK.exists() else 'legacy')
    (folder/'manifest').write_text(json.dumps(fingerprints(folder)))
    print('Verified rollback copy',folder,flush=True)
    return folder


def mark_version():
    # Keep the last actually seen release across skipped upgrades. Beta builds
    # wrote the installation marker but did not yet track release notes.
    previous=MARK.read_text().strip() if MARK.exists() else ''
    if previous and previous!=VERSION and (ROOT/'settings.db').is_file():
        with closing(sqlite3.connect(ROOT/'settings.db')) as c,c:
            if c.execute("select 1 from sqlite_master where name='prefs'").fetchone():
                c.execute("insert or ignore into prefs values('news_seen',?)",(json.dumps(previous),))
    MARK.write_text(VERSION)


def before_start():
    # Pacman never manipulates personal files. Snapshot on first launch before migrations.
    if HERE not in (ROOT/'app',Path('/usr/lib/relay-iptv')):return
    if MARK.exists() and MARK.read_text()==VERSION:return
    if (ROOT/'settings.db').exists():snapshot(False)
    mark_version()


def launcher():
    MENU.parent.mkdir(exist_ok=True,parents=True)
    app=ROOT/'app'
    MENU.write_text(f"""[Desktop Entry]
Type=Application
Name=Relay IPTV
Comment=Browse IPTV channels and play with MPV
Exec=/usr/bin/python "{app}/relay.py"
Icon={app}/relay.svg
Terminal=false
Categories=AudioVideo;Video;Player;TV;
Keywords=TV;M3U;IPTV;MPV;
""")


def swap(source):
    """Import-test the staged application before renaming the current installation."""
    target=ROOT/'app'
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        stage=Path(tmp)/'new'
        stage.mkdir(mode=0o700)
        for path in [*source.glob('*.py'),*(source/name for name in ASSETS)]:
            if path.is_file():shutil.copy2(path,stage)
        helper=os.getenv('RELAY_GH')
        if not helper:
            candidate=target/'gh' if source==HERE else source/'gh'
            if candidate.is_file():helper=str(candidate)
        if helper:
            binary=Path(helper).resolve(strict=True)
            if binary.name!='gh' or not os.access(binary,os.X_OK):raise ValueError('Invalid GitHub CLI path')
            (stage/'gh').symlink_to(binary)
        subprocess.run(['/usr/bin/python','-B','-c','import relay'],cwd=stage,check=True)
        old=Path(tmp)/'old'
        if target.exists():target.rename(old)
        try:stage.rename(target)
        except Exception:
            if old.exists():old.rename(target)
            raise
    launcher()


def install():
    ROOT.mkdir(parents=True,exist_ok=True,mode=0o700)
    if (ROOT/'app').exists() or (ROOT/'settings.db').exists():snapshot()
    if (ROOT/'settings.db').exists():
        import library,portable
        with closing(library.settings()) as c:portable.read_backup(portable.automatic(c,'before-upgrade'))
    swap(HERE)
    verify(ROOT);mark_version()


def restore(folder,data_only=False):
    folder=Path(folder).resolve()
    if folder.parent!=ROOT.resolve() or not folder.name.startswith('rollback-') or not (folder/'version').is_file():
        raise ValueError('Choose a verified Relay rollback directory')
    if not (folder/'manifest').is_file() or json.loads((folder/'manifest').read_text())!=fingerprints(folder):
        raise ValueError('Rollback files are missing or changed')
    if not data_only and not (folder/'app'/'relay.py').exists():raise ValueError('Use --restore-data after downgrading the package')
    if not (folder/'settings.db').is_file():raise ValueError('No saved settings')
    verify(folder)
    snapshot(not data_only)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        for path in folder.glob('*.db'):shutil.copyfile(path,Path(tmp)/path.name)
        verify(Path(tmp))
        if not data_only:swap(folder/'app')
        for path in ROOT.glob('*.db'):
            if not (folder/path.name).exists():path.unlink()
            for suffix in ('-wal','-shm','-journal'):Path(str(path)+suffix).unlink(missing_ok=True)
        for path in Path(tmp).glob('*.db'):path.replace(ROOT/path.name)
    verify(ROOT)
    MARK.write_text((folder/'version').read_text())


def uninstall(purge=False):
    # Only remove the script install and launchers which point at it.
    for entry in (MENU,LOGIN):
        if entry.is_file() and str(ROOT/'app'/'relay.py') in entry.read_text():entry.unlink()
    if (ROOT/'app').is_symlink() or (ROOT/'app'/'__pycache__').is_symlink():raise ValueError('Expected a local application directory')
    if (ROOT/'app'/'relay.py').exists():
        for name in (*ASSETS,'gh','*.py','__pycache__/*.pyc'):
            for p in (ROOT/'app').glob(name):p.unlink()
        for path in (ROOT/'app'/'__pycache__',ROOT/'app'):
            if path.exists() and not any(path.iterdir()):path.rmdir()
    if purge:
        for pattern in ('*.db','*.db-wal','*.db-shm','*.db-journal','local-*.xml','logos/*','backups/*.relay','.installed-version'):
            for path in ROOT.glob(pattern):
                if path.is_file() and path.suffix!='.ts' and path.parent.resolve() in (ROOT.resolve(),(ROOT.resolve()/'logos'),(ROOT.resolve()/'backups')):
                    path.unlink()
        print('Personal databases, logos and built-in backups removed. Recordings, keyring entries and rollback folders are retained.')


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    for action in ('install','backup','uninstall','purge-data'):group.add_argument('--'+action,action='store_true')
    group.add_argument('--rollback',metavar='DIRECTORY')
    group.add_argument('--restore-data',metavar='DIRECTORY')
    args=parser.parse_args()
    if os.geteuid()==0:parser.error('Run as your desktop user')
    if os.getenv('DBUS_SESSION_BUS_ADDRESS'):
        result=subprocess.run(['busctl','--user','list','--no-legend'],stdout=subprocess.PIPE,text=True,check=True)
        if any(line.startswith('io.local.RelayIPTV ') for line in result.stdout.splitlines()):
            parser.error('Quit Relay IPTV, including the tray, and try again.')
    if args.install:install()
    elif args.backup:snapshot()
    elif args.rollback or args.restore_data:restore(args.rollback or args.restore_data,bool(args.restore_data))
    elif args.uninstall:uninstall()
    elif args.purge_data:
        if input('Remove Relay databases, preferences and built-in backups? Type REMOVE to confirm: ')=='REMOVE':uninstall(True)


if __name__=='__main__':main()
