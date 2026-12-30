# SPDX-License-Identifier: GPL-3.0-or-later
"""Version and opt-in read-only release checks. Never run remote code."""
from pathlib import Path
import os,re,subprocess,tempfile,shutil,shlex

VERSION='1.0.0-rc.3'
DISPLAY='1.0 RC3'
PROJECT='https://github.com/tihsamikah/relay-iptv'
HERE=Path(__file__).resolve().parent


def version_key(tag):
    m=re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)\.(\d+)(?:\.(\d+))?)?',tag)
    if not m:return None
    return (*map(int,m.group(1,2,3)),('alpha','beta','rc',None).index(m[4]),int(m[5] or 0),int(m[6] or 0))


def candidate(tags,preview):
    tags=[t for t in tags if t.startswith('v') and version_key(t) and (preview or '-' not in t)]
    return max(tags,key=version_key,default='')


def notes(text,tag):
    blocks=re.split(r'(?m)^## ',text)
    for block in blocks[1:]:
        if block.split('\n',1)[0].strip()==tag.lstrip('v'):
            return block.partition('\n')[2].strip()[:5000]
    return ''


def check(preview):
    # Tags are the release source for both stable and prerelease builds.
    with tempfile.TemporaryDirectory() as tmp:
        gh=shutil.which('gh') or shutil.which(str(HERE/'gh'))
        auth=['-c','credential.helper=!'+shlex.quote(gh)+' auth git-credential'] if gh else []
        def git(*args):
            return subprocess.check_output(['git','-c','credential.interactive=false',*auth,*args],
                cwd=tmp,env=dict(os.environ,GIT_TERMINAL_PROMPT='0',GIT_ASKPASS='/bin/false',SSH_ASKPASS='/bin/false'),
                stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True,timeout=20)
        remote=PROJECT+'.git'
        tags=git('ls-remote','--tags','--refs',remote,'refs/tags/v*')
        tag=candidate([line.split('/')[-1] for line in tags.splitlines()],preview)
        if not tag or version_key(tag)<=version_key(VERSION):return tag,''
        git('init','--bare','-q')
        git('fetch','--no-tags','--depth=1',remote,'refs/tags/'+tag)
        return tag,notes(git('show','FETCH_HEAD:CHANGELOG.md'),tag)
