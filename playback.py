"""Embedded video and a bounded live-stream recovery loop."""
import ctypes as ct
import threading
from tuning import playback_options
import json, os, subprocess, time
from pathlib import Path
from gi.repository import Gtk,GLib

bridge=ct.CDLL(str(Path(__file__).with_name('video.so')))
P,S,I=ct.c_void_p,ct.c_char_p,ct.c_int
for name,ret,args in [('text',None,[P,S,P,ct.c_size_t]),('create',P,[]),('pending',I,[P]),('render',I,[P]),
                      ('set',None,[P,S,S]),('get',ct.c_double,[P,S]),('load',I,[P,I]),
                      ('stop',None,[P]),('destroy',None,[P])]:
    fn=getattr(bridge,'video_'+name)
    fn.argtypes=args;fn.restype=ret

class Pipeline:
    def __init__(self,url):
        # The provider URL enters curl over a private pipe, never via argv or the environment.
        if len(url)>4096 or not url.startswith(('http://','https://')) or any(ord(ch)<32 for ch in url):
            raise ValueError()
        self.processes=[]
        self.bitrate=-1
        try:
            net=subprocess.Popen(['curl','-q','--silent','--fail','--location','--globoff',
                '--proto','=http,https','--proto-redir','=http,https','--connect-timeout','12',
                '--speed-time','30','--speed-limit','1','--config','-'],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            self.processes.append(net)
            net.stdin.write(('url = '+json.dumps(url,ensure_ascii=False)+'\n').encode())
            net.stdin.close()
            ff=subprocess.Popen(['ffmpeg','-nostdin','-loglevel','quiet','-progress','pipe:2','-dts_delta_threshold','1',
                '-protocol_whitelist','pipe','-i','pipe:0','-map','0:v:0','-map','0:a?','-map','0:s?',
                '-c','copy','-f','mpegts','pipe:1'],stdin=net.stdout,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            self.processes.append(ff)
            threading.Thread(target=self.measure,args=(ff.stderr,),daemon=True).start()
            net.stdout.close()
            self.fd=os.dup(ff.stdout.fileno())
            ff.stdout.close()
        except Exception:
            self.close()
            raise
    def measure(self,stream):
        # FFmpeg reports the average remuxed transport bitrate even for pipe input.
        with stream:
            for line in stream:
                if line.startswith(b'bitrate=') and b'kbits/s' in line:
                    try:self.bitrate=float(line.partition(b'=')[2].split(b'kbits/s')[0])*1000
                    except ValueError:pass
    def close(self):
        for p in self.processes:
            if p.poll() is None:p.kill()
        for p in self.processes:p.wait()
        self.processes.clear()

class Player:
    def __init__(self,prefs,report,guard,opened,record):
        self.record=record
        self.opened=opened
        self.guard=guard;self.generation=0;self.released={};self.ref=None
        self.prefs=prefs;self.report=report
        self.area=Gtk.GLArea(focusable=True,hexpand=True,vexpand=True,auto_render=False)
        self.area.set_required_version(3,0)
        self.area.connect('realize',self.realize)
        self.area.connect('unrealize',self.destroy)
        self.area.connect('render',self.render)
        self.area.add_tick_callback(self.frame)
        self.handle=None;self.url=None;self.pipe=None;self.paused=False
        self.retries=0;self.wait_until=0;self.draws=0;self.frames=0;self.target=prefs["buffer"]
        GLib.timeout_add(1000,self.tick)
    def realize(self,area):
        area.make_current()
        import locale;locale.setlocale(locale.LC_NUMERIC,"C")
        if not area.get_error():self.handle=bridge.video_create()
        if not self.handle:self.report('OpenGL unavailable. Check the graphics driver.')
        elif self.url:self.start()
    def destroy(self,area):
        self.stop()
        if self.handle:
            area.make_current();bridge.video_destroy(self.handle);self.handle=None
    def frame(self,*_):
        if self.handle and bridge.video_pending(self.handle):self.area.queue_render()
        return True
    def render(self,*_):
        if self.handle:
            self.frames+=bridge.video_render(self.handle);self.draws+=1
        return True
    def set(self,key,value):
        if self.handle:bridge.video_set(self.handle,key.encode(),str(value).encode())
    def get(self,key):
        return bridge.video_get(self.handle,key.encode()) if self.handle else -1
    def text(self,key):
        if not self.handle:return ''
        dest=ct.create_string_buffer(256)
        bridge.video_text(self.handle,key.encode(),dest,len(dest))
        return dest.value.decode('utf-8','replace')
    def play(self,url,ref):
        self.stop();self.url=url;self.ref=ref;self.retries=0;self.reconnections=0;self.target=self.prefs["buffer"]
        if self.handle:self.start()
        elif self.area.get_realized():self.report('Could not initialise OpenGL video.')
    def start(self):
        self.wait_until=0
        self.generation+=1
        generation=self.generation
        def valid():return generation==self.generation and self.url is not None and bool(self.handle)
        def blocked(reason):
            if valid():
                self.stop()
                self.report('Blocked  ·  '+reason)
        self.guard(self.ref,self.released.get(self.ref,0),valid,self.open_stream,blocked)
    def configure(self,reset=True):
        if reset:self.target=self.prefs['buffer']
        self.set('cache-pause-wait',self.target)
        for key,value in playback_options(self.prefs).items():self.set(key,value)

    def open_stream(self):
        self.set('mute','yes' if self.prefs['muted'] else 'no')
        self.set('pause','no');self.set('volume',self.prefs['volume'])
        self.configure(False)
        self.frames=0;self.raised=False
        self.set('aid','auto');self.set('sid','auto')
        self.last_move=time.monotonic();self.previous=None;self.healthy=0
        self.report('Connecting…' if not self.retries else f'Reconnecting  ·  attempt {self.retries} of 3')
        try:
            self.pipe=Pipeline(self.url)
            if bridge.video_load(self.handle,self.pipe.fd)<0:raise OSError()
            if self.retries:self.reconnections+=1
            self.opened()
        except (OSError,ValueError):
            self.stop();self.report('Could not start the stream. Check curl and FFmpeg.')
    def disconnect(self):
        if self.pipe:
            self.pipe.close();self.pipe=None
            self.released[self.ref]=time.monotonic()
        if self.handle:bridge.video_stop(self.handle)
    def stop(self):
        self.generation+=1
        self.url=None;self.wait_until=0;self.paused=False;self.disconnect()
    def pause(self):
        if not self.pipe:return
        self.paused=not self.paused
        self.set('pause','yes' if self.paused else 'no')
        self.last_move=time.monotonic()
        self.report('Paused' if self.paused else 'Playing')
    def tick(self):
        if not self.url or not self.handle or self.paused:return True
        now=time.monotonic()
        if self.wait_until:
            if now>=self.wait_until:self.start()
            return True
        if not self.pipe:return True
        pos=self.get('video-pts')
        if pos<0:pos=self.get('time-pos')
        if pos>=0 and pos!=self.previous:
            self.raised=False;self.previous=pos;self.last_move=now;self.healthy+=1
            if self.healthy>=60:self.retries=0
            self.record('playing',self.pipe.bitrate)
            cache=self.get('demuxer-cache-duration')
            width,height=int(self.get('width')),int(self.get('height'))
            self.report('Live'+(f'   ·   {width} × {height}' if width>0 and height>0 else '')+
                       (f'   ·   {cache:.0f}s buffered' if 0<=cache<3600 else ''))
        else:
            self.healthy=0
            elapsed=now-self.last_move
            if elapsed>2 and self.previous is not None and self.prefs['adaptive'] and not self.raised:
                self.target=min(60,self.target+5);self.raised=True
                self.set('cache-pause-wait',self.target)
            limit=self.prefs['stall']+(self.target if self.previous is None or self.text('paused-for-cache')=='yes' else 0)
            closed=self.pipe.processes[-1].poll() is not None
            if self.previous is not None:self.record('stalled')
            if elapsed>2:self.report('Buffering…')
            if elapsed>=limit or (closed and elapsed>3):
                self.disconnect()
                if self.record('failure'):return True
                if self.prefs['recover'] and self.retries<3:
                    self.retries+=1;delay=2**self.retries
                    self.wait_until=now+delay
                    self.report(f'Stream stalled  ·  retrying in {delay}s')
                else:
                    self.url=None;self.report('Stream stopped. Select the channel to retry.')
        return True
