"""Bounded local telemetry. Reports contain only typed samples and fixed event names."""
import json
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


def export(path,fields,history,events):
    # Never serialize raw subprocess output, provider text, settings or exceptions.
    versions={}
    for key in ('mpv','ffmpeg'):
        match=re.match(key+r' (?:version )?[vn]?(\d+(?:\.\d+)+)',fields.get(key,''))
        if match:versions[key]=match[1]
    with private_file(path) as out:
        json.dump(dict(relay='1.0.0-alpha.3.1',versions=versions,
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
                cr.set_source_rgb(.11,.13,.19);cr.paint()
                if not values:return
                scale=max(.01,max(values))
                cr.set_source_rgb(*[(.45,.89,.78),(.65,.55,1),(1,.69,.44)][index])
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
        graphs=self.playback_graphs(body)
        errors=label('','muted');errors.set_wrap(True)
        add(body,label('RECENT ERRORS','cap'),errors)
        def refresh():
            if not d.get_visible():return False
            current.set_text('Decoder   '+(self.player.text('hwdec-current') or 'Idle')+
                             f'      ·      {len(self.history)} / 180 samples')
            if self.player.pipe:
                try:
                    used=json.loads(self.player.text('demuxer-cache-state'))['total-bytes']/1048576
                    disk=self.player.text('cache-on-disk')
                    memory.set_text(f'Packet cache   {used:.1f} / {self.player.budget} MiB     ·     Disk cache   {disk}')
                except (KeyError,TypeError,ValueError):memory.set_text('Waiting for cache measurements…')
            else:memory.set_text('No active stream')
            self.refresh_graphs(graphs)
            errors.set_text('\n'.join(time.strftime('%H:%M:%S',time.localtime(t))+'   '+e
                                      for t,e in reversed(self.events)) or 'No recent errors')
            return True
        result=label('Versions, playback samples and error types only.','muted',True)
        def save():
            dialog=Gtk.FileDialog(initial_name='relay-diagnostics.json')
            def finish(dialog,task):
                try:
                    path=dialog.save_finish(task).get_path()
                    export(path,fields,self.history,self.events)
                    result.set_text('Report saved')
                except GLib.Error:return
                except (OSError,ValueError,TypeError):result.set_text('Could not write report')
            dialog.save(d,None,finish)
        p.append(add(box(False,8),result,button('Export report',save),button('Close',d.close)))
        d.present();refresh();GLib.timeout_add_seconds(1,refresh)
