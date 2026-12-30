# SPDX-License-Identifier: GPL-3.0-or-later
"""Local recording and backup policies. Playback never opens a second stream."""
import hashlib,re
import shutil
import time
from contextlib import closing
from pathlib import Path
from gi.repository import Gtk,GLib
from widgets import add,box,button,label,scroll,background,later
from station import multiline
from library import ROOT,db,by_key
import epg
import portable

GIB=1024**3


def legacy_episode(key,title,description,start):
    identity=' '.join(description.casefold().split()) or str(int(start))
    return hashlib.sha256(f'{key}\0{title.casefold()}\0{identity}'.encode()).hexdigest()


def episode(key,title,description,start):
    # XMLTV episode-num precedes the subtitle and synopsis in the guide.
    text=' '.join(description.casefold().split())
    first=text.partition(' · ')[0]
    number=re.fullmatch(r's(?:eason)?\s*(\d+)\s*e(?:pisode)?\s*(\d+)',first)
    if number:
        text='s%de%d'%tuple(map(int,number.groups()))
    elif re.fullmatch(r'(?:\d+(?:/\d+)?\s*\.\s*){1,2}(?:\d+(?:/\d+)?)?|\d+|ep\d+\.\d+',first):
        text=first.replace(' ','')
    return legacy_episode(key,' '.join(title.split()),text,start)


def inventory(archive,folder,prefs,now):
    used=0
    eligible=[]
    for item in archive:
        path=Path(item['path'])
        try:
            if path.is_symlink() or not path.is_file():continue
            size=path.stat().st_size
        except OSError:continue
        used+=size
        if (item['status']=='Saved' and item.get('watched') and not item.get('protected')
                and path.parent==folder and path.suffix=='.ts'):
            eligible.append((item,size))
    remaining=used
    limit=prefs['quota']*GIB
    remove=[]
    for item,size in sorted(eligible,key=lambda x:x[0]['start']):
        if now-item['start']>=prefs['keep_days']*86400 or (limit and remaining>=limit):
            remove.append(item)
            remaining-=size
    return used,remove


def spin(panel,title,value,lo,hi):
    w=Gtk.SpinButton.new_with_range(lo,hi,1)
    w.set_value(value)
    panel.append(add(box(False,8),label(title,'',True),w))
    return w


class Housekeeping:
    def at_limit(self):
        limit=self.prefs['quota']*GIB
        return bool(limit and inventory(self.archive,self.rec_dir,self.prefs,time.time())[0]>=limit)

    def maintenance(self):
        now=time.time()
        if now<getattr(self,'next_maintenance',0):return
        self.next_maintenance=now+60
        if self.read('auto_clean',False) and not self.local_window and not self.capture:
            _,items=inventory(self.archive,self.rec_dir,self.prefs,now)
            for item in items:
                try:Path(item['path']).unlink()
                except OSError:
                    self.log_notice('Cleanup failed',item['title']);continue
                self.archive.remove(item)
                self.log_notice('Removed watched recording',item['title'])
            if items:self.write('archive',self.archive)
        try:
            parent=next(x for x in (self.rec_dir,*self.rec_dir.parents) if x.exists())
            low=shutil.disk_usage(parent).free<self.prefs['warn_gb']*GIB
            if low and not getattr(self,'low_warned',False):self.announce('Low disk space',self.space())
            self.low_warned=low
        except (OSError,StopIteration):pass
        if now>=getattr(self,'series_due',0):
            self.series_due=now+1800
            self.scan_series(now)
        hours=self.prefs['backup_hours']
        if hours and now-self.read('backup_time',0)>=hours*3600 and not getattr(self,'backing_up',False):
            self.backing_up=True
            folder=Path(self.read('backup_dir',str(ROOT/'backups')))
            keep=self.prefs['backup_keep']
            def done(ok):
                self.backing_up=False
                if ok:self.write('backup_time',now)
                self.log_notice('Scheduled backup','Verified' if ok else 'Failed. Check folder permissions and free space.')
            def run():
                try:
                    with closing(db('settings')) as c:portable.scheduled(c,folder,keep)
                except Exception:later(done,False)
                else:later(done,True)
            background(run)

    def scan_series(self,now):
        from planner import conflict
        rules=self.read('series',[])
        if not rules or not (ROOT/'guide.db').exists():return
        seen={x.get('episode') for x in [*self.jobs,*self.archive] if x.get('status','Saved') in ('Recording','Finalising','Saved')}
        skipped=self.read('skipped_episodes',[])
        seen.update(k for k in skipped if isinstance(k,str))
        count=missed=0
        with closing(db('guide')) as guide:
            for rule in rules:
                row=by_key(rule['key'])
                if not row:continue
                for title,start,end,desc,category,art in epg.resolve(guide,self.state,row[0],row[3],now,32503680000):
                    if start<=now or title.casefold()!=rule['title'].casefold():continue
                    token=episode(row[0],title,desc,start)
                    if token in seen or legacy_episode(row[0],title,desc,start) in seen:continue
                    job=dict(key=row[0],channel=row[1],title=title,description=desc,art=art,
                             start=start-rule['lead'],end=end+rule['tail'],repeat=0,episode=token,priority=rule.get('priority',1),series=True)
                    if any(conflict(job,x) for x in self.jobs):
                        missed+=1
                    self.jobs.append(job);seen.add(token);count+=1
        if count:self.write('record_schedule',self.jobs)
        if count or missed:self.log_notice('Series scan',f'{count} scheduled · {missed} conflicts in calendar')

    def storage_settings(self):
        d,p=self.dialog('Recording storage',560,510)
        used,_=inventory(self.archive,self.rec_dir,self.prefs,time.time())
        p.append(label(f'{used/GIB:.2f} GiB in library   ·   '+self.space(),'live',True))
        quota=spin(p,'Maximum GiB (0 for unlimited)',self.prefs['quota'],0,100000)
        warn=spin(p,'Warn below free GiB (0 for off)',self.prefs['warn_gb'],0,500)
        days=spin(p,'Keep watched recordings for days',self.prefs['keep_days'],1,3650)
        auto=Gtk.CheckButton(label='Automatically remove eligible watched recordings',active=self.read('auto_clean',False))
        add(p,auto,multiline('Only saved, unprotected files in the current folder qualify. At the limit, the oldest watched recordings may be removed early.'),label('SERIES RULES','cap'))
        rows=box(True,6);p.append(scroll(rows))
        for rule in self.read('series',[]):
            line=box(False,6)
            def remove(r=rule,w=line):
                self.write('series',[v for v in self.read('series',[]) if v!=r]);rows.remove(w)
            rows.append(add(line,label(rule['title'],'',True),button('Remove rule',remove,tip='Already queued recordings stay scheduled')))
        def save():
            values=dict(quota=quota.get_value_as_int(),warn_gb=warn.get_value_as_int(),keep_days=days.get_value_as_int())
            def commit():
                self.prefs.update(values);self.write('options',self.prefs)
                self.write('auto_clean',auto.get_active());d.close()
            if not auto.get_active():return commit()
            _,items=inventory(self.archive,self.rec_dir,self.prefs|values,time.time())
            preview,b=self.dialog('Review automatic deletion',500,390)
            add(b,multiline(f'{len(items)} eligible now. Future qualifying files will be deleted permanently.'),
                scroll(multiline('\n'.join(Path(x['path']).name for x in items) or 'No eligible recordings.')),
                add(box(False,8),button('Cancel',preview.close),button('Enable automatic deletion',lambda:(preview.close(),commit()))))
            preview.present()
        add(p,button('Review and save',save,'primary'));d.present()

    def backup_settings(self):
        d,p=self.dialog('Automatic backups',525)
        folder=Gtk.Entry(text=self.read('backup_dir',str(ROOT/'backups')))
        def choose():
            def chosen(obj,result):
                try:path=obj.select_folder_finish(result).get_path()
                except GLib.Error:return
                if path:folder.set_text(path)
            Gtk.FileDialog().select_folder(d,None,chosen)
        add(p,label('Backup folder','cap'),add(box(False,6),folder,button('Choose folder',choose)))
        folder.set_hexpand(True)
        hours=spin(p,'Hours between backups (0 for off)',self.prefs['backup_hours'],0,720)
        keep=spin(p,'Scheduled backups to keep',self.prefs['backup_keep'],1,365)
        logos=Gtk.CheckButton(label='Include copies of custom local logos',active=self.prefs['include_logos'])
        note=multiline('Runs while Relay is open. Excludes recordings, source addresses and logins. Use Playlist tools to restore.')
        def save():
            path=Path(folder.get_text()).expanduser()
            if not path.is_absolute():note.set_text('Select a local folder.');return
            self.write('backup_dir',str(path))
            self.prefs.update(backup_hours=hours.get_value_as_int(),backup_keep=keep.get_value_as_int(),include_logos=logos.get_active())
            self.write('options',self.prefs);d.close()
            self.next_maintenance=0;self.schedule()
        add(p,logos,note,button('Save',save,'primary'));d.present()
