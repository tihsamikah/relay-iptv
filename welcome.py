# SPDX-License-Identifier: GPL-3.0-or-later
"""First-run preferences. Commit only when the selected playlist imports."""
from pathlib import Path
from gi.repository import Gtk,GLib
from widgets import add,box,button,label,scroll
from station import multiline
from tuning import PROFILES,BUDGETS,WINDOWS
from tvguide import choice,spin
from provider import identity


def first_run(app):
    return not app.feeds and app.read('options') is None and not app.read('welcome_skipped',False)


class Welcome:
    def __init__(self,app,window,source,save):
        self.app=app
        self.window=window
        self.pages=Gtk.Stack(vexpand=True)
        self.pages.add_named(scroll(source),'0')
        self.limit=spin(1,999,1,1)
        self.country=Gtk.Entry(placeholder_text='Country code, e.g. GB',max_length=30)
        self.lang=Gtk.Entry(placeholder_text='Language, e.g. en',max_length=30)
        self.extra=Gtk.Entry(placeholder_text='Optional extra XMLTV URL or local path',visibility=False)
        self.profile=choice(list(PROFILES))
        self.buffer=spin(1,60,1,app.prefs['buffer'])
        self.profile.connect('notify::selected',lambda *_:self.buffer.set_value(list(PROFILES.values())[self.profile.get_selected()]['buffer']))
        self.ram=choice([f'{v:,} MiB' for v in BUDGETS],app.prefs['ram'])
        self.window_size=choice(['Off']+[f'{x} minutes' for x in WINDOWS[1:]],app.prefs['window'])
        self.before=spin(0,60,1,app.prefs['pad_before'])
        self.after=spin(0,60,1,app.prefs['pad_after'])
        self.folder=label(str(app.rec_dir),'muted',True)
        self.folder.set_tooltip_text(str(app.rec_dir))
        self.path=app.rec_dir
        def choose():
            def done(obj,res):
                try:path=obj.select_folder_finish(res).get_path()
                except GLib.Error:return
                if path:
                    self.path=Path(path);self.folder.set_text(path);self.folder.set_tooltip_text(path)
            Gtk.FileDialog().select_folder(window,None,done)
        def row(title,w):return add(box(False,8),label(title,'',True),w)
        guides=add(box(True,12),label('Provider and listings','channel'),
            row('Maximum concurrent streams',self.limit),
            multiline('Start with one unless your subscription allows more. Relay shares one stream with its recorder. Xtream limits are checked before connecting.'),
            self.extra,label('Preferred region and language','channel'),self.country,self.lang,
            multiline('These preferences help guide matching and channel ranking. All playlist channels stay available.'))
        player=add(box(True,10),label('Playback and recording','channel'),row('Playback profile',self.profile),
            row('Initial buffer in seconds',self.buffer),row('Rewind window',self.window_size),row('RAM budget',self.ram),
            multiline('Playback and rewind use memory. Only recordings and saved clips write video to disk.'),
            add(box(False,8),self.folder,button('Choose folder',choose)),row('Minutes before recording',self.before),
            row('Minutes after recording',self.after))
        self.pages.add_named(scroll(guides),'1');self.pages.add_named(scroll(player),'2')
        self.index=0
        self.step=label('','live',True)
        def skip():
            app.write('welcome_skipped',True);window.close()
        self.back=button('Back',lambda:self.go(self.index-1))
        self.next=button('Continue',lambda:save() if self.index==2 else self.go(self.index+1),'primary')
        self.nav=add(box(False,8),button('Set up later',skip),self.step,self.back,self.next)
        self.go(0)

    def go(self,index):
        self.index=index
        self.pages.set_visible_child_name(str(index))
        self.step.set_text(f'Step {index+1} of 3')
        self.back.set_sensitive(index>0)
        self.next.set_label('Import library' if index==2 else 'Continue')

    def submit(self,jobs,login,error):
        if not any(k=='channels' for k,_ in jobs):
            self.go(0);error.set_text('Choose a playlist to continue.');return
        extra=self.extra.get_text().strip()
        if extra and ('guide',extra) not in jobs:jobs.append(('guide',extra))
        options=dict(list(PROFILES.values())[self.profile.get_selected()],buffer=self.buffer.get_value_as_int(),
                     window=self.window_size.get_selected(),ram=self.ram.get_selected(),
                     pad_before=self.before.get_value_as_int(),pad_after=self.after.get_value_as_int())
        self.app.setup_pending=(identity(jobs[0][1]),self.limit.get_value_as_int(),options,self.path,
                                self.country.get_text().strip(),self.lang.get_text().strip())
        self.window.close();self.app.load(jobs,login)


def finish_setup(app,ok):
    pending=getattr(app,'setup_pending',None)
    if not pending:return
    app.setup_pending=None
    ref,limit,options,path,country,lang=pending
    if not ok or ref not in app.enabled:
        app.sources_dialog(welcome=True);return
    app.prefs.update(options)
    app.rec_dir=path
    app.write('options',app.prefs)
    app.write('record_dir',str(path))
    app.write('policy/'+ref,dict(limit=limit,delay=2,strict=True))
    app.write('preferred_country',country)
    app.write('rank_language',lang)
    app.paint_meter()
