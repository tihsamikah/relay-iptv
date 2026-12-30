# SPDX-License-Identifier: GPL-3.0-or-later
"""Desktop navigation, local history and passive resource measurements."""
import json
import os
import time
from pathlib import Path
from gi.repository import Gtk,GLib
from widgets import box,add,button,label,scroll,style
from station import clear,multiline
from library import ROOT,info
from controls import duration


class Workspace:
    def sections(self,inner):
        self.provider_list=box(True,1)
        self.draw_providers()
        providers=scroll(self.provider_list)
        providers.set_vexpand(False);providers.set_propagate_natural_height(True)
        providers.set_max_content_height(128)
        self.provider_section=Gtk.Expander(label='Providers',expanded=self.read('providers_open',False))
        self.provider_section.set_child(providers)
        self.provider_section.connect('notify::expanded',lambda w,*_:self.write('providers_open',w.get_expanded()))
        self.group_section=Gtk.Expander(expanded=self.read('groups_open',True))
        self.group_section.set_label_widget(self.groupcount)
        self.group_section.connect('notify::expanded',self.expand_groups)
        inner.append(add(box(False,5),self.provider_section))
        inner.append(add(box(False,4),self.group_section,button('Manage',self.manage,'flat')))
        self.expand_groups(self.group_section)

    def expand_groups(self,widget,*_):
        visible=widget.get_expanded()
        self.gscroll.set_visible(visible);self.filter.set_visible(visible)
        if self.read('groups_open')!=visible:self.write('groups_open',visible)

    def nav_settings(self):
        for name,key in [('Recent','nav_recent'),('Favourites','nav_fav')]:
            widget=self.buttons[name]
            if name=='Favourites':widget=widget.get_parent()
            widget.set_visible(self.prefs[key])
        self.provider_section.set_visible(self.prefs['nav_sources'])
        self.nav_tools.set_visible(self.prefs['nav_tools'])

    def remember_search(self,term):
        term=term.strip()
        if not term or '://' in term or len(term)>120:return
        previous=self.read('recent_terms',[])
        items=[term]+[s for s in previous if s!=term][:19]
        if previous!=items:self.write('recent_terms',items)

    def log_notice(self,title,body):
        now=int(time.time())
        self.write('notifications',[[now,title,body],*self.read('notifications',[])[:99]])

    def activity(self):
        d,p=self.dialog('Recent activity',580,540)
        mode=Gtk.DropDown.new_from_strings(['Search history','Notifications'])
        rows=box(True,5)
        def key():return 'notifications' if mode.get_selected() else 'recent_terms'
        def search(term):
            d.close()
            if self.mini:self.picture()
            if self.full:self.fullscreen()
            self.choose('All channels',None,term)
        def draw(*_):
            clear(rows)
            for item in self.read(key(),[]):
                if mode.get_selected():
                    t,title,body=item
                    rows.append(add(box(True,4),label(time.strftime('%d %b  %H:%M',time.localtime(t))+'   '+title,'live',True),multiline(body)))
                else:rows.append(button(item,lambda term=item:search(term),'flat'))
            if not rows.get_first_child():rows.append(label('No recent activity.','muted'))
        mode.connect('notify::selected',draw)
        add(p,add(box(False,8),mode,label('','',True),button('Clear history',lambda:(self.write(key(),[]),draw()))),scroll(rows))
        draw();d.present()

    def compact_mode(self):
        if not self.playing:return
        if not self.compact:
            self.normal_size=(*self.win.get_default_size(),self.win.is_maximized(),self.split.get_position(),self.guide)
            self.win.unmaximize();self.guide=False
        self.compact=not self.compact
        self.compact_btn.set_label('Restore' if self.compact else '◫')
        for w in (self.header,self.tools_row,self.pagination,self.sidebar,self.stopbtn,self.tunebtn,self.wide):
            w.set_visible(not self.compact)
        self.win.set_size_request(*( (590,360) if self.compact else (880,560) ))
        if self.compact:
            self.win.set_default_size(*self.read('compact_size',[840,480]))
            self.show_sidebar(False);self.split.set_position(265)
        else:
            self.write('compact_size',list(self.win.get_default_size()))
            w,h,maximised,position,self.guide=self.normal_size
            self.win.set_default_size(w,h)
            if maximised:self.win.maximize()
            self.split.set_position(position)
        self.toolbar();self.update(self.page,True)

    def resource_tick(self):
        now=time.monotonic()
        state={k:(v.split() or ["0"])[0] for k,v in (line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)}
        cpu=time.process_time()
        used=int(state['VmRSS'])/1024
        self.cpu=100*(cpu-self.cpu_last)/max(.01,now-self.cpu_time)
        self.cpu_last=cpu;self.cpu_time=now;self.rss=used
        if self.soak:
            s=self.soak
            s['peak']=max(s['peak'],used)
            s['peak_cpu']=max(s['peak_cpu'],self.cpu)
            s['peak_streams']=max(s['peak_streams'],int(bool(self.player.pipe)))
            if self.player.pipe:
                disk=self.player.text('cache-on-disk')
                if disk in ('yes','no'):
                    s['cache_samples']+=1
                    s['disk_cache_samples']+=int(disk=='yes')
                if not self.player.paused and self.player.text('paused-for-cache')!='yes':
                    s['active']+=1
                    if s['active']==600:s['warm']=used
            if self.idle_guard.wanted and not (self.idle_guard.cookie or self.idle_guard.pending):
                s['idle_gaps']+=1
            if now-s['start']>=s['hours']*3600:self.end_soak()
        return True

    def start_soak(self,hours):
        if self.soak or hours not in (1,4,8,24):return
        self.soak=dict(start=time.monotonic(),base=self.rss,peak=self.rss,active=0,
                       cache_samples=0,disk_cache_samples=0,idle_gaps=0,hours=hours,
                       incidents=self.incidents,recovered=self.player.recovered_total,
                       peak_cpu=self.cpu,peak_streams=int(bool(self.player.pipe)))

    def end_soak(self):
        if not self.soak:return
        s=self.soak;self.soak=None
        self.write('last_soak',self.soak_text(s))
        self.write('stability_metrics',self.soak_metrics(s))
        self.log_notice('Stability test',self.read('last_soak'))

    def soak_metrics(self,s):
        trend={'warm_rss_delta_mib':round(self.rss-s['warm'],1)} if s.get('warm') is not None else {}
        return dict(**trend,cache_samples=s['cache_samples'],disk_cache_samples=s['disk_cache_samples'],
                    idle_gaps=s['idle_gaps'],elapsed_s=round(time.monotonic()-s['start']),active_s=s['active'],
                    interruptions=self.incidents-s['incidents'],reconnects=self.player.recovered_total-s['recovered'],
                    peak_rss_mib=round(s['peak'],1),peak_cpu_percent=round(s['peak_cpu'],1),peak_local_streams=s['peak_streams'])

    def soak_text(self,s):
        trend=f"   ·   {self.rss-s['warm']:+.0f} MiB since minute 10" if s.get('warm') is not None else ''
        return (f"{duration(time.monotonic()-s['start'])} elapsed   ·   ~{s['active']} s active   ·   "
                f"{self.incidents-s['incidents']} interruptions   ·   {self.player.recovered_total-s['recovered']} reconnects\n"
                f"Peak CPU {s['peak_cpu']:.1f}%   ·   Peak local streams {s['peak_streams']}\n"
                f"Memory {s['base']:.0f} → {self.rss:.0f} MiB   ·   peak {s['peak']:.0f} MiB{trend}\n"
                f"Disk cache on {s['disk_cache_samples']}/{s['cache_samples']} samples   ·   Missing idle guard {s['idle_gaps']} samples")

    def resources(self):
        """Collect local process statistics for the passive viewing test."""
        d,p=self.dialog('Resources',565,590)
        rows=box(True,10);metrics={}
        for name in ('App memory including packets','CPU (100% = one core)','Video decoder','Packet cache','Active stream','Playlist index','Guide index','Source snapshots','Logo cache','Startup / last query'):
            metrics[name]=label('—','channel',True);metrics[name].set_xalign(1)
            rows.append(add(box(False,6),label(name,'muted'),metrics[name]))
        interval=Gtk.DropDown.new_from_strings(['1 hour','4 hours','8 hours','24 hours'])
        status=multiline('')
        def toggle():
            if self.soak:self.end_soak()
            elif not self.playing:status.set_text('Start playback first.');return
            else:self.start_soak((1,4,8,24)[interval.get_selected()])
            update()
        run=button('Start test',toggle)
        add(p,rows,label('PLAYBACK STABILITY','cap'),multiline('Measures normal viewing once per second. No additional streams are opened.'),
            add(box(False,8),interval,run),status)
        def update():
            if not d.get_visible():return False
            def size(pattern):return f"{sum(x.stat().st_size for x in ROOT.glob(pattern))/1048576:,.1f} MiB"
            player=self.player
            values=[f'{self.rss:,.0f} MiB',f'{self.cpu:.1f}%',player.text('hwdec-current') or 'Idle',
                self.buffer_info() if player.pipe else 'Idle','1 local   ·   '+self.meter.get_text() if player.pipe else '0 local',
                size('channels.db'),size('guide.db'),size('feed-*.db'),f"{len(self.logos.memory)} in RAM   ·   "+('Disk allowed' if self.logos.disk else 'RAM only'),
                f"{self.launch_ms:.0f} / {self.query_ms:.0f} ms"]
            for w,v in zip(metrics.values(),values):w.set_text(v);w.set_tooltip_text(v)
            run.set_label('Finish test' if self.soak else 'Start test')
            interval.set_sensitive(not self.soak)
            run.set_sensitive(bool(self.playing or self.soak))
            if self.soak:interval.set_selected((1,4,8,24).index(self.soak['hours']))
            status.set_text(self.soak_text(self.soak) if self.soak else self.read('last_soak','Start playback to begin.'))
            return True
        d.present();update();GLib.timeout_add_seconds(1,update)
