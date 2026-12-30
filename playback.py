# SPDX-License-Identifier: GPL-3.0-or-later
"""Embedded video and a bounded live-stream recovery loop."""
import ctypes as ct
import threading
from session_stats import Session,failure_reason
from recovery import Signal,BufferPlan,cause
from tuning import playback_options, WINDOWS, BUDGETS
import json, os, subprocess, time
from pathlib import Path
from gi.repository import Gtk,GLib

bridge=ct.CDLL(str(Path(__file__).with_name('video.so')))
P,S,I=ct.c_void_p,ct.c_char_p,ct.c_int
for name,ret,args in [('faults',I,[P]),('signature',I,[]),('dump',I,[P,S,S,S]),('local',I,[P,S]),('seek',I,[P,ct.c_double]),('text',None,[P,S,P,ct.c_size_t]),('create',P,[]),('pending',I,[P]),('render',I,[P]),
                      ('set',None,[P,S,S]),('get',ct.c_double,[P,S]),('load',I,[P,I]),
                      ('stop',None,[P]),('destroy',None,[P])]:
    fn=getattr(bridge,'video_'+name)
    fn.argtypes=args;fn.restype=ret

class Pipeline:
    """Own the curl and FFmpeg processes for one tune and transfer the read descriptor to libmpv."""
    def __init__(self,url):
        # The provider URL enters curl over a private pipe, never via argv or the environment.
        if len(url)>4096 or not url.startswith(('http://','https://')) or any(ord(ch)<32 for ch in url):
            raise ValueError()
        self.processes=[]
        self.bitrate=-1;self.timing_warning=0;self.warnings=0
        try:
            net=subprocess.Popen(['curl','-q','--silent','--fail','--location','--globoff',
                '--proto','=http,https','--proto-redir','=http,https','--connect-timeout','12',
                '--speed-time','30','--speed-limit','1','--write-out','%{stderr}%{http_code}','--config','-'],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            self.processes.append(net)
            # URLs may include credentials. Pass the escaped config on stdin
            # so process listings contain neither the path nor the query.
            net.stdin.write(('url = '+json.dumps(url,ensure_ascii=False)+'\n').encode())
            net.stdin.close()
            # Keep the existing codecs. Generate missing presentation times
            # and let the TS demuxer correct large clock discontinuities.
            ff=subprocess.Popen(['ffmpeg','-nostdin','-loglevel','warning','-progress','pipe:2','-dts_delta_threshold','1',
                '-fflags','+genpts+discardcorrupt',
                '-protocol_whitelist','pipe','-i','pipe:0','-map','0:v:0','-map','0:a?','-map','0:s?',
                '-c','copy','-f','mpegts','pipe:1'],stdin=net.stdout,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            self.processes.append(ff)
            threading.Thread(target=self.measure,args=(ff.stderr,),daemon=True).start()
            net.stdout.close()
            # Hand a distinct descriptor to video_load. Python can then close
            # its file object without racing libmpv's asynchronous load.
            self.fd=os.dup(ff.stdout.fileno())
            ff.stdout.close()
        except Exception:
            self.close()
            raise
    def measure(self,stream):
        """Drain FFmpeg stderr even when diagnostics are closed so a full pipe cannot stall playback."""
        # FFmpeg reports the average remuxed transport bitrate even for pipe input.
        with stream:
            for line in stream:
                # Keep a timestamp only. Never retain FFmpeg messages or provider URLs.
                if any(tag in line.lower() for tag in (b'non-monoton',b'invalid dts',b'invalid pts',b'invalid video timestamp',b'invalid audio pts',b'timestamp discontinuity',b'timestamps are unset')):
                    self.timing_warning=time.monotonic();self.warnings+=1
                if line.startswith(b'bitrate=') and b'kbits/s' in line:
                    try:self.bitrate=float(line.partition(b'=')[2].split(b'kbits/s')[0])*1000
                    except ValueError:pass
    def close(self):
        for p in self.processes:
            if p.poll() is None:p.kill()
        for p in self.processes:p.wait()
        if self.processes and self.processes[0].stderr:self.processes[0].stderr.close()
        self.processes.clear()

class Player:
    """Own the GL area and one live transport across bounded reconnect attempts."""
    def __init__(self,prefs,report,guard,opened,record):
        self.tracks={};self.session=Session()
        self.quiet=False;self.sampled=0;self.signature=-1;self.incident=lambda reason:None
        self.record=record
        self.opened=opened
        self.guard=guard;self.generation=0;self.released={};self.ref=None
        self.profile={}
        self.note=lambda message:None
        self.recall=lambda base:0
        self.remember=lambda base,target:None
        self.plan=None
        self.prefs=prefs;self.report=report
        self.area=Gtk.GLArea(focusable=True,hexpand=True,vexpand=True,auto_render=False)
        self.area.set_required_version(3,0)
        self.area.connect('realize',self.realize)
        self.area.connect('unrealize',self.destroy)
        self.area.connect('render',self.render)
        self.area.add_tick_callback(self.frame)
        self.handle=None;self.url=None;self.pipe=None;self.paused=False
        self.recovered_total=0;self.retries=0;self.wait_until=0;self.draws=0;self.frames=0;self.target=prefs["buffer"]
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
            fresh=bridge.video_render(self.handle)
            if fresh:self.last_frame=time.monotonic()
            self.frames+=fresh;self.draws+=1
            if self.pipe and (self.prefs['freeze'] or self.prefs['black']) and time.monotonic()-self.sampled>=.8:
                self.signature=bridge.video_signature();self.sampled=time.monotonic()
        return True
    def set(self,key,value):
        if self.handle:bridge.video_set(self.handle,key.encode(),str(value).encode())
    def get(self,key):
        return bridge.video_get(self.handle,key.encode()) if self.handle else -1
    def text(self,key):
        if not self.handle:return ''
        dest=ct.create_string_buffer(16384 if key=="demuxer-cache-state" else 256)
        bridge.video_text(self.handle,key.encode(),dest,len(dest))
        return dest.value.decode('utf-8','replace')
    def play(self,url,ref):
        """Begin a new viewing session. Automatic reconnects use start() to retain statistics."""
        self.stop();self.session=Session();self.url=url;self.ref=ref;self.retries=0;self.reconnections=0
        self.reset_plan()
        if self.handle:self.start()
        elif self.area.get_realized():self.report('Could not initialise OpenGL video.')
    def start(self):
        """Ask the provider guard for a slot. Only the current generation can open a stream."""
        self.wait_until=0
        self.generation+=1
        generation=self.generation
        def valid():return generation==self.generation and self.url is not None and bool(self.handle)
        def blocked(reason):
            if valid():
                if self.retries:self.note('Reconnect blocked by provider policy')
                self.stop()
                self.report('Blocked  ·  '+reason)
        def connect():
            # A delayed policy response may belong to an earlier tune request.
            if valid() and not self.pipe:self.open_stream()
        self.guard(self.ref,self.released.get(self.ref,0),valid,connect,blocked)
    def reset_plan(self):
        base=self.profile.get('buffer',self.prefs['buffer'])
        self.adaptive=self.profile.get('adaptive',self.prefs['adaptive'])
        self.plan=BufferPlan(base,self.recall(base) if self.adaptive and self.url else 0)
        self.target=self.plan.target
        self.set('cache-pause-wait',self.target)
        if self.pipe and self.minutes:self.set('cache-secs',self.minutes*60+self.target)

    def tune(self,healthy):
        if not self.adaptive:return
        if healthy:
            learned=self.plan.advance()
            if learned is not None:self.remember(self.plan.base,learned)
        else:self.plan.stall()
        if self.target==self.plan.target:return
        self.target=self.plan.target
        self.set('cache-pause-wait',self.target)
        if self.minutes:self.set('cache-secs',self.minutes*60+self.target)
        reason='Stable playback' if healthy else 'Playback stalled'
        self.note(f'{reason}  ·  RAM buffer target {self.target}s')

    def configure(self,reset=True):
        if reset:self.reset_plan()
        self.set('cache-pause-wait',self.target)
        for key,value in playback_options(self.prefs|self.profile).items():self.set(key,value)

    def seek_range(self):
        """Return (earliest, position, safe live edge) in seconds, or None before cache data exists."""
        if not self.pipe or not self.minutes:return None
        pos=self.get('time-pos')
        try:
            cache=json.loads(self.text('demuxer-cache-state'))
            ranges=cache['seekable-ranges']
            interval=next(r for r in reversed(ranges) if r['start']-1<=pos<=max(r['end']+1,cache.get('cache-end',0) if r is ranges[-1] else 0))
            start,end=max(0,interval['start']),interval['end']
        except (KeyError,ValueError,StopIteration,TypeError):return None
        if pos<0 or end<=start:return None
        # Preserve the normal forward safety buffer at the live end.
        live=max(start,min(end,cache.get('cache-end',end)-self.target))
        return max(start,live-self.minutes*60),pos,live

    def seek_to(self,position,live=False):
        span=self.seek_range()
        if not span:return
        start,pos,end=span
        if live and self.paused:self.pause()
        if live and pos>=end:return
        target=min(end,max(start,position))
        if bridge.video_seek(self.handle,target)>=0:
            self.last_move=time.monotonic()

    def open_stream(self):
        """Apply RAM limits and saved track choices before attaching the new pipe."""
        self.minutes=WINDOWS[self.prefs['window']]
        self.budget=BUDGETS[self.prefs['ram']] if self.minutes else 256
        # libmpv lends unused forward space to the back cache.
        self.set('demuxer-max-bytes',str((self.budget-1)*1048576))
        self.set('demuxer-max-back-bytes',1048576 if self.minutes else 0)
        self.set('cache-secs',self.minutes*60+self.target if self.minutes else 3600)

        self.set('mute','yes' if self.quiet or self.prefs['muted'] else 'no')
        self.set('pause','no');self.set('volume',self.prefs['volume'])
        self.configure(False)
        self.signal=Signal();self.signature=-1
        self.set('af','@relay:lavfi=[astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level]' if self.prefs['audio_loss'] else '')
        self.frames=0;self.audio_at_stall=None;self.decoder_warning=0;self.resumed=False
        self.set('aid','auto')
        for key,value in self.tracks.items():self.set(key,value)
        self.seen_warnings=0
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
        """Reap the transport before starting the provider release delay."""
        if self.pipe:
            self.pipe.close();self.pipe=None
            self.released[self.ref]=time.monotonic()
        if self.handle:bridge.video_stop(self.handle)
    def stop(self):
        self.generation+=1
        self.url=None;self.wait_until=0;self.paused=False;self.disconnect()
    def pause(self):
        if not self.pipe:return
        self.signal=Signal()
        self.paused=not self.paused
        self.set('pause','yes' if self.paused else 'no')
        self.last_move=time.monotonic()
        self.report('Paused' if self.paused else 'Playing')
    def keep_rolling(self,now):
        # If unread content fills the budget, advance the paused frame
        # inside the existing cache so that the network pipe can keep reading.
        if not self.minutes or now-self.last_move<3:return
        span=self.seek_range()
        if span is None:return
        start,pos,edge=span
        try:forward=json.loads(self.text('demuxer-cache-state')).get('fw-bytes',0)
        except (ValueError,AttributeError):return
        if pos<start or forward>(self.budget-1)*1048576*.95:
            self.seek_to(min(edge,max(start,pos)+min(10,(edge-pos)/4)))

    def tick(self):
        """Poll player progress on the GTK timer. Keep the callback registered while idle."""
        if not self.url or not self.handle:return True
        if self.paused:
            if self.pipe:self.keep_rolling(time.monotonic())
            return True
        now=time.monotonic()
        if self.wait_until:
            if now>=self.wait_until:self.start()
            return True
        if not self.pipe:return True
        faults=bridge.video_faults(self.handle)
        if faults&1:self.decoder_warning=now
        if faults&2:self.pipe.timing_warning=now
        if isinstance(getattr(self,'session',None),Session):
            total=self.pipe.warnings
            self.session.warnings+=max(0,total-self.seen_warnings)+int(bool(faults&2))
            self.seen_warnings=total
        pos=self.get('video-pts')
        if pos<0:pos=self.get('time-pos')
        if pos>=0 and pos!=self.previous:
            reason=self.signal.check(self,now)
            if reason and self.prefs['recover']:
                self.interrupt(reason,now);return True
            if self.healthy==2 and self.retries and not self.resumed:
                self.note(f'Playback resumed on attempt {self.retries}  ·  target {self.target}s')
                self.resumed=True;self.recovered_total+=1
            self.audio_at_stall=None
            self.previous=pos;self.last_move=now;self.healthy+=1
            self.tune(True)
            if self.healthy>=60 and not self.signal.since:self.retries=0
            self.record('playing',self.pipe.bitrate)
            cache=self.get('demuxer-cache-duration')
            width,height=int(self.get('width')),int(self.get('height'))
            self.report('Live'+(f'   ·   {width} × {height}' if width>0 and height>0 else '')+
                       (f'   ·   {cache:.0f}s buffered' if 0<=cache<3600 else ''))
        else:
            self.healthy=0
            elapsed=now-self.last_move
            if self.audio_at_stall is None:self.audio_at_stall=self.get('audio-pts')
            if elapsed>2 and self.previous is not None:self.tune(False)
            limit=self.prefs['stall']+(self.target if self.previous is None or self.text('paused-for-cache')=='yes' else 0)
            # Let buffered packets drain after a network fault. If playback has
            # actually stopped, avoid waiting out the full startup timeout.
            closed=self.pipe.processes[-1].poll() is not None
            failed=self.pipe.processes[0].poll() not in (None,0,23)
            if failed and self.get('demuxer-cache-duration')<=0:closed=True
            if self.pipe.timing_warning>self.last_move and not closed:
                # Give FFmpeg a short bounded window to correct discontinuities.
                limit=max(limit,8)
            if self.previous is not None:self.record('stalled')
            if elapsed>2:self.report('Buffering…')
            if elapsed>=limit or (closed and elapsed>3):
                audio=self.get('audio-pts')
                reason=cause(self.pipe.processes[0].poll(),self.pipe.processes[-1].poll(),
                             self.pipe.timing_warning>0 and now-self.pipe.timing_warning<limit+5,
                             self.audio_at_stall>=0 and audio>self.audio_at_stall+.5,
                             self.text('paused-for-cache')=='yes',
                             self.decoder_warning>0 and now-self.decoder_warning<limit+5)
                net=self.pipe.processes[0]
                code=net.poll()
                http=0
                if code==22:
                    raw=net.stderr.read(4).strip()
                    if len(raw)==3 and raw.isdigit():http=int(raw)
                self.interrupt(failure_reason(code,http,reason),now)
        return True

    def interrupt(self,reason,now):
        """Release the failed pipe and schedule a bounded retry using monotonic time."""
        self.plan.stable=0
        self.incident(reason);self.disconnect()
        if self.record('failure'):return
        if self.prefs['recover'] and self.retries<3:
            # Space retries by 2, 4 and 8 seconds to avoid hammering a failed
            # provider. The account guard still runs before each new request.
            self.retries+=1;delay=2**self.retries
            self.wait_until=now+delay
            self.note(f'Retry {self.retries}/3 in {delay}s  ·  RAM target {self.target}s')
            self.report(f'{reason}  ·  retrying in {delay}s')
        else:
            self.note('Three retries exhausted' if self.retries>=3 else 'Automatic reconnect is off')
            self.url=None;self.report('Stream stopped  ·  '+reason)
