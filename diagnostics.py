# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded local telemetry. Reports contain only typed samples and fixed event names."""
import json,math
from release import VERSION
import re
import subprocess
import time
from gi.repository import Gtk, GLib
from widgets import add, background, box, button, label, later, scroll
from portable import private_file

from recovery import REASONS
EVENTS=REASONS+('Blocked','Stream stopped. Select the channel to retry.','Could not start the stream. Check curl and FFmpeg.',
        'OpenGL unavailable. Check the graphics driver.','Could not initialise OpenGL video.',
        'Stream interrupted','Keyring lookup failed')


def probe():
    def run(*args):
        try:
            return subprocess.check_output(args,timeout=4,stderr=subprocess.DEVNULL,text=True).strip()
        except (OSError,subprocess.SubprocessError):return ''
    gpu=run('nvidia-smi','--query-gpu=name,driver_version','--format=csv,noheader')
    if not gpu:gpu=run('glxinfo','-B')
    fields={}
    for tool in ('mpv','ffmpeg'):
        line=run(tool,'--version' if tool=='mpv' else '-version')
        fields[tool]=line.splitlines()[0][:70] if line else 'Unavailable'
    if 'OpenGL renderer' in gpu:
        gpu=' · '.join(l.partition(': ')[2] for l in gpu.splitlines() if l.startswith(('OpenGL renderer','OpenGL version')))
    fields['GPU / driver']=gpu.splitlines()[0][:90] if gpu else 'Unknown'
    methods=run('mpv','--no-config','--hwdec=help')
    fields['MPV backends']=', '.join(k for k in ('nvdec','vaapi','vdpau','vulkan') if k in methods) or 'Unknown'
    return fields


def numeric(values,allowed):
    return {k:v for k,v in values.items() if k in allowed and type(v) in (float,int) and math.isfinite(v)}


def export(path,fields,history,events,live=None,stability=None):
    # Never serialize raw subprocess output, provider text, settings or exceptions.
    versions={}
    for key in ('mpv','ffmpeg'):
        match=re.match(key+r' (?:version )?[vn]?(\d+(?:\.\d+)+)',fields.get(key,''))
        if match:versions[key]=match[1]
    with private_file(path) as out:
        json.dump(dict(relay=VERSION,versions=versions,
            live=numeric(live or {},{'cpu_percent','rss_mib','cache_mib','budget_mib','local_streams','provider_limit','reported_streams','interruptions','reconnects'}),
            stability=numeric(stability or {},{'elapsed_s','active_s','interruptions','reconnects','peak_rss_mib','peak_cpu_percent','peak_local_streams','warm_rss_delta_mib','disk_cache_samples','idle_gaps','cache_samples'}),
            columns=['buffer_seconds','bitrate_mbps','dropped_frames'],
            samples=[[float(a),float(b),int(c)] for a,b,c in history],
            events=[[int(t),e] for t,e in events if e in EVENTS]),out,indent=2,allow_nan=False)


class Diagnostics:
    def event(self,message):
        if message in EVENTS:self.events.append((time.time(),message))

    def playback_graphs(self,body,height=56):
        graphs=[]
        for i,name in enumerate(('Buffer · seconds','Bitrate · Mb/s','Dropped frames · cumulative')):
            caption=label('','channel',True);area=Gtk.DrawingArea(content_height=height)
            def plot(w,cr,width,height,index=i):
                values=[s[index] for s in self.history]
                light=self.prefs['theme']==2 and height>=50
                cr.set_source_rgb(*((.9,.92,.97) if light else (.11,.13,.19)));cr.paint()
                if not values:return
                scale=max(.01,max(values))
                colors=[(.02,.43,.38),(.34,.24,.78),(.72,.32,.04)] if light else [(.45,.89,.78),(.65,.55,1),(1,.69,.44)]
                cr.set_source_rgb(*colors[index])
                cr.set_line_width(2)
                for x,v in enumerate(values):
                    cr.line_to(x*width/max(30,len(values)-1),height-3-v*(height-6)/scale)
                cr.stroke()
            area.set_draw_func(plot);graphs.append((name,caption,area))
            add(body,caption,area)
        return graphs

    def refresh_graphs(self,graphs):
        for i,(name,caption,area) in enumerate(graphs):
            caption.set_text(name+'     '+(str(self.history[-1][i]) if self.history else '—'))
            area.queue_draw()

    def diagnostics(self):
        d,p=self.dialog('Diagnostics',580,650)
        body=box(True,7);p.append(scroll(body))
        system=label('Checking local playback tools…','muted')
        system.set_wrap(True);body.append(system)
        fields={}
        def loaded(data):
            fields.update(data)
            system.set_text('\n'.join(f'{k}    {v}' for k,v in data.items()))
        background(lambda:later(loaded,probe()))
        current=label('','live');body.append(current)
        memory=label('','muted');body.append(memory)
        metrics={}
        readings=label('','channel');readings.set_wrap(True)
        add(body,readings,add(box(False,8),button('Stability test',self.resources),button('Health check',self.health_check)))
        add(body,add(box(False,8),button('Frame drops',self.drop_log),button('Playback quality',self.health_dialog)))
        graphs=self.playback_graphs(body)
        errors=label('','muted');errors.set_wrap(True)
        add(body,label('RECENT ERRORS','cap'),errors)
        def refresh():
            if not d.get_visible():return False
            metrics.clear()
            metrics.update(cpu_percent=round(self.cpu,1),rss_mib=round(self.rss,1),
                           local_streams=int(bool(self.player.pipe)),interruptions=self.incidents,
                           reconnects=self.player.recovered_total)
            connections=f"{metrics['local_streams']} local"
            if self.account:
                limit=self.policy(self.account)['limit']
                metrics['provider_limit']=limit
                sample=self.samples.get(self.account)
                if sample and sample.active is not None:
                    metrics['reported_streams']=sample.active
                    connections+=f' · {sample.active} reported'
                    age=max(0,int(time.time()-self.readings.get(self.account,time.time())))
                    connections+=f' ({age}s ago)'
                elif self.account.startswith('xc:'):connections+=' · usage unknown'
                connections+=f' · configured limit {limit}'
                if sample and sample.effective(limit)<limit:
                    connections+=f' · effective {sample.effective(limit)}'
            readings.set_text(f"CPU {self.cpu:.1f}%   ·   RAM {self.rss:.1f} MiB   ·   {connections}\n"
                              f"{self.incidents} interruptions   ·   {self.player.recovered_total} successful reconnects")
            current.set_text('Decoder   '+(self.player.text('hwdec-current') or 'Idle')+
                             f'      ·      {len(self.history)} / 180 samples')
            if self.player.pipe:
                try:
                    used=json.loads(self.player.text('demuxer-cache-state'))['total-bytes']/1048576
                    metrics.update(cache_mib=round(used,2),budget_mib=self.player.budget)
                    disk=self.player.text('cache-on-disk')
                    memory.set_text(f'Packet cache   {used:.1f} / {self.player.budget} MiB     ·     Disk cache   {disk}')
                except (KeyError,TypeError,ValueError):memory.set_text('Waiting for cache measurements…')
            else:memory.set_text('No active stream')
            self.refresh_graphs(graphs)
            errors.set_text('\n'.join(time.strftime('%H:%M:%S',time.localtime(t))+'   '+e
                                      for t,e in reversed(self.events)) or 'No recent errors')
            return True
        result=label('Numeric metrics, versions and event types only.','muted',True)
        def save():
            dialog=Gtk.FileDialog(initial_name='relay-diagnostics.json')
            def finish(dialog,task):
                try:
                    path=dialog.save_finish(task).get_path()
                    stability=self.soak_metrics(self.soak) if self.soak else self.read('stability_metrics',{})
                    export(path,fields,self.history,self.events,metrics,stability)
                    result.set_text('Report saved')
                except GLib.Error:return
                except (OSError,ValueError,TypeError):result.set_text('Could not write report')
            dialog.save(d,None,finish)
        p.append(add(box(False,8),result,button('Export report',save),button('Close',d.close)))
        d.present();refresh();GLib.timeout_add_seconds(1,refresh)
