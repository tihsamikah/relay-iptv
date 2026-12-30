# SPDX-License-Identifier: GPL-3.0-or-later
"""Xtream live TV. Resolve stream credentials from session memory or the desktop keyring."""
import hashlib
import io
import json
import subprocess
from urllib.parse import urlsplit, urlencode, quote

class LoginError(Exception):
    pass

accounts = {}

def account(server, user, password):
    server = server.strip().rstrip('/')
    u = urlsplit(server)
    if (u.scheme not in ('http','https') or not u.hostname or u.username is not None
            or u.query or u.fragment or any(ch.isspace() for ch in server) or u.port == 0):
        raise ValueError()
    if server.endswith('/player_api.php'):
        server = server.rsplit('/',1)[0]
    if not user.strip() or not password:
        raise ValueError()
    return server,user.strip(),password

def reference(login):
    return 'xc:' + hashlib.sha256(json.dumps(login[:2]).encode()).hexdigest()

def remember(login):
    """Cache login for this process and return whether the desktop keyring also saved it."""
    ref = reference(login)
    accounts[ref] = login
    try:
        result = subprocess.run(['secret-tool','store','--label=Relay IPTV • Xtream Codes',
                                 'application','io.local.RelayIPTV','account',ref],
                                input=json.dumps(login).encode(),stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,timeout=60)
        return result.returncode == 0
    except (OSError,subprocess.TimeoutExpired):
        return False

def lookup(ref):
    """Return the login for an opaque reference or raise LoginError without secret-bearing details."""
    if ref not in accounts:
        try:
            result = subprocess.run(['secret-tool','lookup','application','io.local.RelayIPTV',
                                     'account',ref],capture_output=True,timeout=60,check=True)
            login = account(*json.loads(result.stdout))
            if reference(login)!=ref: raise ValueError()
            accounts[ref]=login
        except Exception:
            raise LoginError() from None
    return accounts[ref]

def endpoint(login, action=None, *, account_info=False):
    server,user,password=login
    args=dict(username=user,password=password)
    if action:args['action']=action
    return server + ('/player_api.php?' if action or account_info else '/xmltv.php?') + urlencode(args)

def stream_url(login, sid):
    server,user,password=login
    if not sid.isdecimal():raise ValueError()
    return f'{server}/live/{quote(user,safe="")}/{quote(password,safe="")}/{sid}.ts'

def items(f):
    # Decode in bounded chunks, including objects split across network reads.
    decoder=json.JSONDecoder()
    reader=io.TextIOWrapper(f,encoding='utf-8-sig')
    buf=''; pos=0; state='['; done=False
    while True:
        while pos<len(buf) and buf[pos].isspace():pos+=1
        if pos==len(buf):
            if done:return
        elif done:raise ValueError()
        elif state=='[':
            if buf[pos]!='[':raise ValueError()
            pos+=1;state='first';continue
        elif state in ('first','comma') and buf[pos]==']':
            done=True;pos+=1;continue
        elif state=='comma':
            if buf[pos]!=',':raise ValueError()
            pos+=1;state='value';continue
        else:
            if buf[pos]!='{':raise ValueError()
            try:
                obj,end=decoder.raw_decode(buf,pos)
            except json.JSONDecodeError:pass
            else:
                yield obj
                pos=end;state='comma';continue
        if len(buf)-pos>8*1024*1024:raise ValueError()
        chunk=reader.read(65536)
        if not chunk:raise ValueError()
        buf=buf[pos:]+chunk;pos=0

def channels(login,source):
    with source(endpoint(login,'get_live_categories')) as f:
        groups={str(x.get('category_id')):str(x.get('category_name') or 'Ungrouped') for x in items(f)}
    ref=reference(login)
    with source(endpoint(login,'get_live_streams')) as f:
        for x in items(f):
            sid=str(x.get('stream_id',''))
            if not sid.isdecimal():continue
            name=str(x.get('name') or 'Unnamed channel')
            group=groups.get(str(x.get('category_id')),'Ungrouped')
            key=hashlib.sha256(stream_url(login,sid).encode()).hexdigest()[:32]
            icon=str(x.get('stream_icon') or '')
            if any(value in icon for value in (login[2],quote(login[2],safe=''))):icon=''
            yield key,name,group,str(x.get('epg_channel_id') or ''),ref+'/'+sid,name.casefold(),icon,str(x.get('country') or ''),str(x.get('language') or '')
