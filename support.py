# SPDX-License-Identifier: GPL-3.0-or-later
"""Help, optional private release notifications and local health checks."""
from contextlib import closing
import re,sqlite3,shutil,tempfile,time
from gi.repository import Gtk,GLib
from widgets import add,box,button,label,scroll,background,later,style
from station import multiline,clear
from library import ROOT
import release
from diagnostics import probe
import portable


def topics(name,query):
    text=(release.HERE/name).read_text()
    for section in re.split(r'(?m)^#{1,3} ',text):
        heading,_,body=section.partition('\n')
        if not body.strip():continue
        body=re.sub(r'\[([^]]+)\]\([^)]+\)',r'\1',body)
        for token in ('**','`'):body=body.replace(token,'')
        if all(word in (heading+' '+body).casefold() for word in query.casefold().split()):
            yield heading,re.sub(r'(?m)^- ','• ',body.strip())


def inspect_local(folder):
    tools=probe()
    result=[(name,tools[name]) for name in ('mpv','ffmpeg','GPU / driver','MPV backends')]
    for tool in ('ffprobe','curl','secret-tool'):
        result.append((tool,'Available' if shutil.which(tool) else 'Not installed'))
    for name,file in [('Preferences','settings'),('Playlist','channels'),('EPG','guide')]:
        path=ROOT/(file+'.db')
        status='Not imported'
        if path.is_file():
            try:
                with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as c:
                    status='Integrity verified' if c.execute('pragma quick_check').fetchall()==[('ok',)] else 'Integrity check failed'
                    if file=='guide' and status=='Integrity verified':
                        status+=' · '+('Current or upcoming listings' if c.execute('select 1 from epg where stop>? limit 1',(time.time(),)).fetchone() else 'No upcoming listings')
            except sqlite3.Error:status='Cannot read database'
        result.append((name,status))
    try:
        parent=next(x for x in (folder,*folder.parents) if x.exists())
        with tempfile.TemporaryFile(dir=parent) as test:test.write(b'1');test.flush()
        status=('Writable' if folder.exists() else 'Parent writable · created on first recording')+f' · {shutil.disk_usage(parent).free/2**30:.1f} GiB free'
    except (StopIteration,OSError):status='Cannot write here'
    result.append(('Recording directory',status))
    status='No built-in backup'
    try:
        backup=max((ROOT/'backups').glob('*.relay'),default=None,key=lambda p:p.stat().st_mtime)
        if backup:
            portable.read_backup(backup)
            status='Verified · '+time.strftime('%d %b %Y  %H:%M',time.localtime(backup.stat().st_mtime))
    except Exception:status='Latest backup could not be verified'
    result.append(('Configuration backup',status))
    return result


def release_status(app):
    record=app.read('release_result',{})
    if record.get('preview')!=app.read('preview_updates',True):return 'Not checked'
    if record.get('error'):return 'Check failed · verify GitHub access'
    tag=record.get('tag')
    if not tag:return 'No releases on this channel'
    return ('Available · '+tag if release.version_key(tag)>release.version_key(release.VERSION)
            else 'Up to date · checked '+time.strftime('%d %b  %H:%M',time.localtime(record['time'])))


def new_releases(previous,current,sections):
    start=release.version_key(previous)
    end=release.version_key(current)
    if not start or not end or start>=end:return []
    return [(v,text) for v,text in sections if release.version_key(v) and start<release.version_key(v)<=end]


class Support:
    def whats_new(self):
        previous=self.read('news_seen','')
        if previous==release.VERSION:return False
        if not previous or not self.read('show_news',True):
            self.write('news_seen',release.VERSION)
            return False
        if (not self.win.is_active() or self.playing or self.busy or self.capture
                or self.local_active or self.pending_job or self.resolving
                or any(job['start']<=time.time()+120 for job in self.jobs)):
            return True
        entries=new_releases(previous,release.VERSION,topics('CHANGELOG.md',''))
        if entries:
            d,p=self.dialog('What’s New in Relay IPTV',650,520,size_key='whats-new')
            d.set_modal(False)
            d.set_destroy_with_parent(True)
            body=box(True,9)
            for v,text in entries:
                body.append(label(release.DISPLAY if v==release.VERSION else v,'live'))
                for line in text.splitlines():
                    if line.strip():
                        item=Gtk.Label(label=line.strip(),xalign=0,wrap=True)
                        if not line.startswith('•'):style(item,'cap')
                        body.append(item)
            disable=Gtk.CheckButton(label='Don’t show after updates')
            disable.connect('toggled',lambda w:self.write('show_news',not w.get_active()))
            def history():
                d.close();self.help_centre(2)
            ok=button('Got it',d.close,'primary')
            add(p,scroll(body),disable,add(box(False,8),button('View full changelog',history),label('','',True),ok))
            d.set_default_widget(ok);d.present();ok.grab_focus()
        self.write('news_seen',release.VERSION)
        return False

    def initial_update(self):
        self.periodic_update()
        return False

    def periodic_update(self):
        if not self.read('notify_updates',False) or self.playing or self.busy or self.capture:return True
        record=self.read('release_result',{})
        if time.time()-record.get('time',0)>86400:self.check_version()
        return True

    def check_version(self,callback=None):
        if getattr(self,'checking_version',False):
            if callback:callback('A check is already in progress.')
            return
        self.checking_version=True
        preview=self.read('preview_updates',True)
        def done(record):
            self.checking_version=False
            self.write('release_result',record)
            tag=record.get('tag')
            if callback:callback(release_status(self))
            elif (tag and release.version_key(tag)>release.version_key(release.VERSION)
                  and self.read('notify_updates',False) and preview==self.read('preview_updates',True)
                  and self.read('last_notified')!=tag):
                self.announce('Relay IPTV update available',tag+' · Open Help → Updates for release notes.')
                self.write('last_notified',tag)
        def run():
            result=dict(time=time.time(),preview=preview)
            try:result['tag'],result['notes']=release.check(preview)
            except Exception:result['error']=True
            later(done,result)
        background(run)

    def help_centre(self,section=0):
        d,p=self.dialog('Help & updates',850,660)
        pages=['User guide','Troubleshooting','Release history','Updates']
        tabs=Gtk.DropDown.new_from_strings(pages);tabs.set_selected(section)
        find=Gtk.SearchEntry(placeholder_text='Search this section',hexpand=True)
        body=box(True,14);view=scroll(body)
        def updates():
            channel=Gtk.DropDown.new_from_strings(['Stable only','Stable and prereleases'])
            channel.set_selected(int(self.read('preview_updates',True)))
            notify=Gtk.CheckButton(label='Notify me of updates when idle',active=self.read('notify_updates',False))
            status=label(release_status(self),'live',True)
            notes=multiline('')
            link=Gtk.LinkButton(uri=release.PROJECT,label='Open private repository')
            def refresh(message):
                status.set_text(message)
                saved=self.read('release_result',{})
                current=saved.get('preview')==self.read('preview_updates',True)
                tag=saved.get('tag') if current else None
                newer=bool(tag and release.version_key(tag)>release.version_key(release.VERSION))
                notes.set_text((saved.get('notes') or 'Read the release notes on GitHub.') if newer else '')
                link.set_uri(release.PROJECT+('/tree/'+tag if newer else ''))
                link.set_label('Review '+tag+' on GitHub' if newer else 'Open private repository')
            def choose(*_):
                self.write('preview_updates',bool(channel.get_selected()))
                self.write('notify_updates',notify.get_active())
                refresh(release_status(self))
            def check():
                status.set_text('Checking GitHub…');self.check_version(refresh)
            channel.connect('notify::selected',choose);notify.connect('toggled',choose)
            refresh(status.get_text())
            add(body,label('Relay IPTV '+release.DISPLAY,'title'),multiline('Checks the private repository using your Git or GitHub CLI login. Optional checks run at most daily while idle. Relay never installs updates automatically.'),
                add(box(False,10),channel,notify),add(box(False,8),button('Check now',check,'primary'),status),
                notes,link,multiline('Quit Relay before upgrading. Pacman users can install a trusted package with pacman -U. Script users can run ./install.sh from the reviewed release. See Troubleshooting for rollback steps.'))
        def draw(*_):
            clear(body);view.get_vadjustment().set_value(0)
            n=tabs.get_selected();find.set_visible(n!=3)
            if n==3:updates();return
            for heading,text in topics(['README.md','HELP.md','CHANGELOG.md'][n],find.get_text()):
                title=label(heading,'channel',True);title.set_wrap(True)
                content=multiline(text);content.set_hexpand(True)
                body.append(style(add(box(True,7),title,content),'recordcard'))
            if not body.get_first_child():body.append(multiline('No topics matched. Try fewer words.'))
        tabs.connect('notify::selected',draw);find.connect('search-changed',draw)
        add(p,add(box(False,10),tabs,find),view,add(box(False,8),button('Shortcuts',self.shortcuts),
            button('Health check',self.health_check),button('Diagnostics',self.diagnostics),
            label('','',True),button('Close',d.close)))
        draw();d.present()
        if section!=3:find.grab_focus()

    def health_check(self):
        d,p=self.dialog('Application health',765,680)
        body=box(True,10);note=label('','muted',True)
        def draw(data):
            clear(body)
            active=self.player.pipe is not None
            disk=self.player.text('cache-on-disk') if active else ''
            decoder=self.player.text('hwdec-current') if active else ''
            guard=self.idle_guard
            ref=self.account
            rows=[('Decoder in use',decoder or ('Software' if active else 'Idle')),
                  ('Video disk cache',('Disabled' if disk=='no' else disk or 'Unknown') if active else 'Configured off · idle'),
                  ('Live stream',f'{int(active)} local · limit {self.policy(ref)["limit"]}' if ref else 'No provider selected'),
                  ('Screensaver inhibition','Active' if guard.cookie else 'Pending' if guard.pending else 'Unavailable' if guard.wanted else 'Not needed'),
                  ('Updates',release_status(self))]
            for k,v in [*rows,*data]:
                key=label(k,'channel');key.set_size_request(195,-1)
                value=multiline(v);value.set_hexpand(True)
                add(body,add(box(False,12),key,value),Gtk.Separator())
            note.set_text('Local snapshot · '+time.strftime('%H:%M:%S')+' · No video connection opened.')
            rerun.set_sensitive(True)
        def start():
            rerun.set_sensitive(False);note.set_text('Checking local tools, backups and databases…')
            directory=self.rec_dir
            def work():
                try:data=inspect_local(directory)
                except Exception:data=[('Local checks','Unable to complete all checks')]
                later(draw,data)
            background(work)
        rerun=button('Check again',start,'primary')
        add(p,scroll(body),add(box(False,10),note,rerun,button('Close',d.close)))
        d.present();start()
