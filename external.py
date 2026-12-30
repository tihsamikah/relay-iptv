# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional directory lookup and local iptv-org/epg channel selection."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
import urllib.request
import time
import tempfile
import subprocess
import xml.etree.ElementTree as ET
import copy
from gi.repository import Gtk,GLib
import catalog
import library
import epg
from widgets import add,box,button,label,background,later,scroll
from station import multiline,clear

DIRECTORY='https://raw.githubusercontent.com/iptv-org/epg/master/GUIDES.md'
PROJECT='https://github.com/iptv-org/epg'
_cached=(0,[])


class Directory(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links={}

    def handle_starttag(self,tag,attrs):
        if tag!='a':return
        link=dict(attrs).get('href') or ''
        parts=urlsplit(link)
        if parts.scheme!='https' or not parts.hostname or parts.username or not parts.path.endswith(('.xml','.xml.gz')):return
        base=link.removesuffix('.gz')
        if base not in self.links or parts.path.endswith('.gz'):self.links[base]=link


def directory():
    global _cached
    if time.monotonic()<_cached[0]:return _cached[1]
    parser=Directory()
    with urllib.request.urlopen(DIRECTORY,timeout=15) as response:
        parser.feed(response.read(1024*1024).decode())
    _cached=time.monotonic()+3600,sorted(parser.links.values())
    return _cached[1]


def select_channels(repo,filters):
    ids=epg.choose_ids(dict(filters,country='',language='')) if filters.get('relevant') or filters.get('ids') else None
    language=filters['language'].casefold()
    country=filters['country'].casefold()
    if ids is None and not country and not language:raise ValueError('Choose a country, language or station IDs first.')
    result=ET.Element('channels');seen=set()
    for path in sorted((repo/'sites').glob('*/*.channels.xml')):
        for node in ET.parse(path).iter('channel'):
            sid=node.get('xmltv_id','')
            if not sid or sid in seen or (ids is not None and sid not in ids):continue
            if country and sid.rsplit('.',1)[-1].casefold()!=country:continue
            if language and node.get('lang','').casefold()!=language:continue
            seen.add(sid);result.append(node)
    if not seen:raise ValueError('No matching channels. Check the project directory and filters.')
    return ET.ElementTree(result)


def generate(repo,tree):
    if not (repo/'package.json').is_file():raise ValueError('Choose a prepared iptv-org/epg checkout.')
    with tempfile.TemporaryDirectory(dir=library.ROOT) as temp:
        selection=Path(temp)/'relay.channels.xml'
        tree.write(selection,encoding='utf-8',xml_declaration=True)
        path=Path(temp)/'guide.xml'
        subprocess.run(['npm','run','grab','--','--channels='+str(selection),'--output='+str(path),'--maxConnections=1'],
                       cwd=repo,check=True,timeout=3600,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if not path.stat().st_size:raise ValueError('No listings were generated.')
        import hashlib
        target=library.ROOT/('local-'+hashlib.sha256(selection.read_bytes()).hexdigest()[:16]+'.xml')
        path.replace(target)
        return str(target)


def external(app):
    d,p=app.dialog('External listings',775,700)
    panel=box(True,10);p.append(scroll(panel))
    note=label('Choose a guide you have permission to use.','muted',True)
    url=Gtk.Entry(placeholder_text='HTTPS XMLTV URL or local XML / XML.GZ path',hexpand=True)
    country=Gtk.Entry(placeholder_text='Country · e.g. gb',hexpand=True)
    lang=Gtk.Entry(placeholder_text='Language · e.g. en',hexpand=True)
    ids=Gtk.Entry(placeholder_text='Optional station IDs, comma separated')
    relevant=Gtk.CheckButton(label='Only IDs from my playlist and approved assignments')
    repo=Gtk.Entry(placeholder_text='Path to trusted iptv-org/epg checkout with npm dependencies installed')
    directory_rows=box(True,4)
    ready=[]
    def options():
        return dict(ids=ids.get_text().strip(),country=country.get_text().strip(),
                    language=lang.get_text().strip(),relevant=relevant.get_active())
    def task(fn,then):
        def finish(value,error):
            panel.set_sensitive(True)
            if error:note.set_text(error)
            else:then(value)
        def work():
            try:value=fn()
            except ValueError as e:later(finish,None,str(e) if str(e).startswith(('Choose','No matching','No listings')) else 'Invalid source or selection.')
            except Exception:later(finish,None,'Could not load listings. Check the project, source and connection.')
            else:later(finish,value,'')
        panel.set_sensitive(False);note.set_text('Working…');background(work)
    def loaded(links):
        clear(directory_rows)
        for link in links:
            directory_rows.append(button(link,lambda v=link:url.set_text(v),'flat'))
        note.set_text(f'{len(links)} HTTPS guides. Choose a regional file, then import.')
    def prepare():
        path=Path(repo.get_text()).expanduser().resolve()
        filters=options()
        def prepared(tree):
            ready[:]=[path,tree,filters]
            run.set_label(f'Generate {len(tree.getroot()):,} stations');run.set_sensitive(True)
            note.set_text('Check the station count and source terms before running npm.')
        task(lambda:select_channels(path,filters),prepared)
    def generate_now():
        path,tree,filters=ready
        if filters!=options() or path!=Path(repo.get_text()).expanduser().resolve():
            note.set_text('Selection changed. Preview again.');return
        def done(path):
            url.set_text(path);country.set_text('');lang.set_text('');ids.set_text('');relevant.set_active(False)
            note.set_text('Local XMLTV generated. Choose Import to use it.')
        run.set_sensitive(False);task(lambda:generate(path,tree),done)
    run=button('Generate locally',generate_now);run.set_sensitive(False)
    def save():
        path=url.get_text().strip()
        if app.busy:note.set_text('Wait for the current update.');return
        if not path.startswith('https://'):
            local=Path(path).expanduser()
            if not local.is_file():note.set_text('Choose an HTTPS guide or local XMLTV file.');return
            path=str(local.resolve())
        feeds=copy.deepcopy(app.feeds)
        guides=[f for f in feeds if f['kind']=='guide']
        f=catalog.new_feed('guide',path,len(guides),0)
        if any(x['ref']==f['ref'] for x in guides):
            note.set_text('Already added. Use Manage or Refresh on the existing guide.');return
        f.update(filters=options(),pending=True,external=True,priority=min(999,max([g['priority'] for g in guides]+[-1])+1),
                 name=urlsplit(path).hostname or 'Local XMLTV')
        feeds.append(f)
        d.close();app.rebuild(feeds=feeds,jobs=[('guide',path)])
    add(panel,add(box(False,8),button('Browse community guides',lambda:task(directory,loaded)),
                  Gtk.LinkButton(uri=PROJECT+'/blob/master/GUIDES.md',label='Directory and terms')),directory_rows,
        url,multiline('Pick a regional feed to limit downloads. Prebuilt files download in full. The filters below keep matching playlist IDs locally. Identical station IDs can fill gaps automatically.'),
        add(box(False,8),country,lang),ids,relevant,Gtk.Separator(),
        add(box(False,8),label('OPTIONAL LOCAL GENERATION','cap',True),Gtk.LinkButton(uri=PROJECT,label='Setup instructions')),
        multiline('Preview chooses stations from local site files before downloading. Generate runs the trusted project’s npm grab script with one connection. Use only authorised sites.'),repo,
        add(box(False,8),button('Preview station count',prepare),run))
    add(p,note,add(box(False,8),button('Cancel',d.close),label('','',True),button('Import guide',save,'primary')))
    d.present()
