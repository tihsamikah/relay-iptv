# SPDX-License-Identifier: GPL-3.0-or-later
"""Provider dashboard and background library publication."""
import contextlib
import copy
import sqlite3
import time
from gi.repository import Gtk,GLib
from widgets import box,add,button,label,scroll,background,later,style
from station import clear,multiline
from provider import Usage
from library import db,info,ROOT
from tuning import PROFILES
import catalog
import external


class Providers:
    def init_catalog(self):
        self.feeds=catalog.bootstrap(self.state,self.prefs)
        self.scope=self.read('scope')
        self.sync_feeds()
        self.provider_cards=None
        self.horizons={}
        self.coverage_serial=0
        self.warned_coverage=set()

    def scan_coverage(self):
        self.coverage_serial+=1
        serial=self.coverage_serial
        feeds=[dict(f) for f in self.feeds if f['kind']=='guide']
        def apply(results):
            if serial!=self.coverage_serial:return
            self.horizons=results
            self.warned_coverage.intersection_update((ref,r[0]) for ref,r in results.items() if r)
            if self.provider_cards:self.paint_cards()
            self.schedule()
        def scan():
            results={}
            for feed in feeds:
                try:results[feed['ref']]=catalog.guide_horizon(feed)
                except (sqlite3.Error,OSError,TypeError):continue
            later(apply,results)
        background(scan)

    def sync_feeds(self):
        self.playlists={f['ref']:f for f in self.feeds if f['kind']=='channels'}
        self.enabled={k:f for k,f in self.playlists.items() if f['enabled']}
        if self.scope not in self.enabled:
            self.scope=None;self.write('scope',None)
        if hasattr(self,'provider_list'):self.draw_providers()

    def follow_crumb(self,widget,uri):
        if uri in ('library','provider'):
            # choose_provider replaces this label's markup. Keep the link alive
            # until GTK finishes dispatching the click that activated it.
            scope=self.scope
            def navigate():
                if not self.exiting and self.scope==scope:
                    self.choose_provider(scope if uri=='provider' else None)
            later(navigate)
        return True

    def choose_provider(self,ref):
        if not self.loaded:return
        self.scope=ref;self.write('scope',ref)
        self.filter.set_text('');self.gstart=0
        self.draw_providers()
        self.library(True,reset=True)

    def draw_providers(self):
        clear(self.provider_list)
        def row(name,ref=None,f=None):
            b=button('',lambda:self.choose_provider(ref),'nav')
            if ref==self.scope:style(b,'active')
            icon=label('▦')
            if f:icon.set_markup(f'<span foreground="{catalog.COLOURS[f["colour"]]}">{catalog.ICONS[f["icon"]]}</span>')
            b.set_child(add(box(False,8),icon,label(name,'',True)));b.set_tooltip_text(name)
            self.provider_list.append(b)
        row('All providers')
        for ref,f in self.enabled.items():row(f['name'],ref,f)

    def feed_for(self,key):
        ref=catalog.source_map([key]).get(key)
        return self.playlists.get(ref) or next(iter(self.enabled.values()),None)

    def reload(self):
        self.load([(f['kind'],f['path']) for f in self.feeds if f['enabled']])

    def schedule(self):
        if self.busy:return
        self.maintenance()
        if getattr(self,'editing_playlist',False):return
        now=time.time()
        for f in self.feeds:
            if f['kind']!='guide' or not f['enabled']:continue
            sample=self.horizons.get(f['ref'])
            if not sample:continue
            token=(f['ref'],sample[0])
            left=catalog.remaining(f,self.horizons,now,sample[0])
            if left<=catalog.LOW_GUIDE and token not in self.warned_coverage:
                self.warned_coverage.add(token)
                message=f"{f['name']} · Typical coverage remaining {left//3600}h {left%3600//60:02}m"
                self.log_notice('Low EPG coverage',message)
                self.notice.set_text(message)
        jobs=catalog.due(self.feeds,now,self.horizons if self.read('smart_epg',True) else {})
        if jobs:self.load(jobs)

    def load(self,jobs,login=None):
        if jobs:self.rebuild(jobs=jobs,login=login)

    def rebuild(self,feeds=None,kinds=(),jobs=None,login=None):
        """Publish updates from a worker and return to GTK for view changes."""
        if self.busy:
            self.notice.set_text('Wait for the current update to finish.');return
        self.busy=True;self.last_try=time.time()
        self.sources.set_sensitive(False);self.refresh.set_sensitive(False)
        current=copy.deepcopy(self.feeds if feeds is None else feeds)
        days=self.prefs['guide_days']
        def progress(message):
            self.notice.set_text(message)
            if self.provider_cards:self.provider_progress.set_text(message)
        def finish(message,ok):
            self.busy=False;self.sources.set_sensitive(True)
            if not ok and jobs:
                # Publication failures roll back the catalog, including attempt
                # times. Keep a session cooldown even when the disk is full.
                for feed in self.feeds:
                    if (feed['kind'],feed['path']) in jobs:feed['attempt']=time.time()
            if ok:
                self.feeds=current;self.sync_feeds()
                if jobs and all(kind=='guide' for kind,_ in jobs) and self.loaded:
                    # Keep playlist selection and group scroll intact for EPG-only jobs.
                    self.update(self.page,True)
                else:
                    self.read_groups();self.library(True)
                self.next_guide=0;self.series_due=0
                if 'guide' in kinds or any(k=='guide' for k,_ in (jobs or [])):self.scan_coverage()
                if jobs and message.startswith('Refresh complete') and self.change_counts and any(k=='channels' for k,_ in jobs):
                    self.announce('Playlist updated','  ·  '.join(f'{v:,} {k.lower()}' for k,v in self.change_counts.items()))
            self.refresh.set_sensitive(self.loaded)
            progress(message);self.log_notice('Library',message)
            if self.provider_cards:self.paint_cards()
            from welcome import finish_setup
            finish_setup(self,ok)
            if ok:self.maintenance()
        def work():
            try:
                with contextlib.closing(db('settings')) as c:
                    if jobs:
                        message=catalog.refresh(c,current,jobs,login,lambda s:later(progress,s),days)
                    else:
                        for kind in kinds:catalog.publish(kind,current,days)
                        catalog.save(c,current);message='Library updated'
                later(finish,message,True)
            except Exception:later(finish,'Update failed. Check your source and free disk space.',False)
        progress('Updating local library…');background(work)

    def providers(self):
        d,p=self.dialog('Providers & guides',755,620)
        self.provider_cards=box(True,8);self.provider_progress=label('','muted',True)
        self.feed_tab=Gtk.DropDown.new_from_strings(['Playlists','XMLTV guides'])
        self.feed_tab.connect('notify::selected',lambda *_:self.paint_cards())
        add(p,add(box(False,8),self.feed_tab,self.provider_progress,button('Refresh enabled',self.reload),
                  button('Add source',self.sources_dialog,'primary')),scroll(self.provider_cards),
            add(box(False,8),button('External listings',lambda:external.external(self)),button('Guide coverage',self.guide_health),button('Channel versions',self.versions),
                label('','',True),button('Close',d.close)))
        d.connect('close-request',lambda *_:setattr(self,'provider_cards',None))
        self.paint_cards();self.monitor();d.present()

    def paint_cards(self):
        if not self.provider_cards:return
        clear(self.provider_cards)
        kind=('channels','guide')[self.feed_tab.get_selected()]
        for f in sorted(self.feeds,key=lambda v:v['priority']):
            if f['kind']!=kind:continue
            ref=f['ref'];n,t=catalog.metadata(f)
            marker=label();marker.set_markup(f'<span size="large" foreground="{catalog.COLOURS[f["colour"]]}">{catalog.ICONS[f["icon"]]}</span>')
            status='Enabled' if f['enabled'] else 'Disabled'
            head=add(box(False,8),marker,label(f['name'],'channel',True),label(status,'live' if f['enabled'] else 'muted'))
            body=style(box(True,5),'recordcard');body.append(head)
            frequency=f"every {f['hours']} h" if f['hours'] else 'manual'
            updated=time.strftime('%d %b %H:%M',time.localtime(t)) if t else 'never'
            body.append(label(f'{n:,} entries   ·   Updated {updated}   ·   {frequency}   ·   Priority {f["priority"]+1}','muted',True))
            if kind=='channels':
                usage=self.samples.get(ref,Usage())
                if ref.startswith('xc:'):
                    body.append(label(usage.display(self.policy(ref)['limit'])+'   ·   '+usage.subscription(time.time()),'live',True))
                else:body.append(label('M3U   ·   Local connection count only','muted'))
            else:
                past=f.get('retention',-1)
                period='global' if past<0 else f'{past} d' if past else 'all'
                available='No cache'
                left=catalog.remaining(f,self.horizons,time.time(),t)
                if t:available='Imported'
                status_line,warning=catalog.guide_status(f,self.horizons if self.read('smart_epg',True) else {},time.time())
                body.append(Gtk.Label(label=status_line,xalign=0,wrap=True,css_classes=['muted']))
                if warning:body.append(label(warning,'editor-error'))
                if left is not None:
                    low=left<=catalog.LOW_GUIDE
                    text=f"Typical coverage remaining   ·   {left//3600}h {left%3600//60:02}m"
                    if low:text+='   ·   Low coverage' if left else '   ·   Check listings'
                    body.append(label(text,'editor-error' if low else 'live'))
                count=f.get('downloads',1 if t else 0)
                unit='download' if f['path'].startswith(('xc:','https://','http://')) else 'import'
                body.append(label(f"{available}   ·   {f['shift']:+} min   ·   History {period}   ·   {count} {unit}"+('s' if count!=1 else ''),'muted',True))
            if f['error']:body.append(label(f['error'],'recording'))
            buttons=add(box(False,6),button('Manage',lambda item=f:self.edit_feed(item)),
                        button('Refresh',lambda item=f:self.load([(item['kind'],item['path'])])))
            buttons.get_last_child().set_sensitive(f['enabled'])
            if kind=='channels':
                buttons.append(button('Limits',lambda r=ref:self.connection_settings(r)))
                buttons.append(button('Combine groups',lambda item=f:self.map_groups(item)))
            body.append(buttons);self.provider_cards.append(body)
        if not self.provider_cards.get_first_child():self.provider_cards.append(multiline('Choose Add source to import an M3U playlist, Xtream account or XMLTV guide.'))

    def edit_feed(self,feed):
        d,p=self.dialog('Manage source',530,570)
        body=box(True,10);p.append(scroll(body))
        fields={}
        def field(k,title,choices=None):
            v=feed.get(k,-1)
            if type(v)==bool:w=Gtk.Switch(active=v)
            elif isinstance(choices,list):
                w=Gtk.DropDown.new_from_strings(choices);w.set_selected(v)
            elif choices:
                w=Gtk.SpinButton.new_with_range(*choices);w.set_value(v)
            else:w=Gtk.Entry(text=v,max_length=65)
            fields[k]=w;body.append(add(box(False,10),label(title,'',True),w))
        field('name','Name');field('enabled','Enabled')
        field('icon','Icon',catalog.ICONS);field('colour','Colour',['Violet','Blue','Jade','Rose','Amber','Plum'])
        field('hours','Refresh hours (0 for manual)',(0,720,1))
        field('priority','Priority index (0 first)',(0,999,1))
        hidden={}
        if feed['kind']=='channels':
            field('profile','Playback',['Global settings',*PROFILES])
            if feed['ref'].startswith('xc:'):field('alerts','Expiry reminders')
            body.append(label('HIDE IN COMBINED VIEWS','cap'))
            for mode,title in zip(catalog.VIEWS,catalog.LABELS):
                hidden[mode]=Gtk.CheckButton(label=title,active=mode in feed['hide']);body.append(hidden[mode])
        else:
            field('shift','Guide time correction (min)',(-1440,1440,1))
            field('retention','Past days (−1 global, 0 all)',(-1,365,1))
            if feed.get('external'):
                body.append(multiline('Local selection for the next refresh. Blank fields allow all IDs.'))
                for key,title in [('country','Playlist country'),('language','Playlist language'),('ids','Station IDs (comma separated)'),('relevant','Only playlist and assigned IDs')]:
                    value=feed.get('filters',{}).get(key,'')
                    widget=Gtk.Switch(active=bool(value)) if key=='relevant' else Gtk.Entry(text=value)
                    fields['filter_'+key]=widget
                    body.append(add(box(False,8),label(title,'',True),widget))
        note=label('Changes apply after rebuilding the local library.','muted',True)
        def apply():
            if self.busy:note.set_text('Wait for the current refresh.');return
            name=fields['name'].get_text().strip()
            if not name or '://' in name:note.set_text('Enter a display name without a URL.');return
            if self.playing and feed['kind']=='channels' and not fields['enabled'].get_active() and self.player.ref==feed['ref']:
                note.set_text('Stop playback before disabling this provider.');return
            feeds=copy.deepcopy(self.feeds)
            item=next(x for x in feeds if (x['ref'],x['kind'])==(feed['ref'],feed['kind']))
            for k,w in fields.items():
                item[k]=(w.get_selected() if isinstance(w,Gtk.DropDown) else w.get_active() if isinstance(w,Gtk.Switch)
                         else w.get_value_as_int() if isinstance(w,Gtk.SpinButton) else w.get_text().strip())
            if item.get('external'):
                item['filters']={k[7:]:item.pop(k) for k in list(item) if k.startswith('filter_')}
            item['hide']=[k for k,w in hidden.items() if w.get_active()]
            self.rebuild(feeds,[item['kind']]);d.close()
        add(p,note,add(box(False,8),button('Cancel',d.close),button('Save',apply,'primary')));d.present()

    def map_groups(self,feed):
        d,p=self.dialog('Combine provider groups',530)
        with contextlib.closing(sqlite3.connect(catalog.cache(feed))) as c:
            groups=[g for g, in c.execute('select g from groups order by g collate nocase')]
        if not groups:return
        source=Gtk.DropDown.new_from_strings(groups);source.set_enable_search(True)
        target=Gtk.Entry(placeholder_text='Combined group name')
        def select(*_):target.set_text(feed['groups'].get(groups[source.get_selected()],''))
        source.connect('notify::selected',select);select()
        def save():
            if self.busy:return
            feeds=copy.deepcopy(self.feeds)
            item=next(x for x in feeds if x['kind']=='channels' and x['ref']==feed['ref'])
            group=groups[source.get_selected()]
            if target.get_text().strip():item['groups'][group]=target.get_text().strip()
            else:item['groups'].pop(group,None)
            self.rebuild(feeds,['channels']);d.close()
        add(p,multiline('Groups sharing a name appear together. Map this source group to a shared name, or clear the field to undo.'),source,target,button('Apply',save,'primary'));d.present()
