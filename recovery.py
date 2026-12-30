# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional signal checks are local and independent of provider requests."""
import json
import time
from widgets import add,box,button,label,scroll

REASONS=('Video clock stopped','Connection closed','Frozen picture','Black screen','Audio lost',
         'Network transfer failed','Stream conversion stopped','Timing discontinuity','Decoder error',
         'Video stalled while audio continued','Buffer depleted')


class BufferPlan:
    """Learn only after uninterrupted playback. One increase per stall."""
    def __init__(self,base,remembered=0):
        self.base=base
        self.target=max(base,min(60,remembered))
        self.saved=self.target
        self.stable=0
        self.stalled=False

    def stall(self):
        self.stable=0
        if self.stalled:return
        self.stalled=True
        self.target=min(60,self.target+5)

    def advance(self):
        self.stalled=False
        self.stable+=1
        if self.stable==60 and self.target!=self.saved:
            self.saved=self.target
            return self.saved
        if self.stable>=300 and self.target>self.base:
            self.target=max(self.base,self.target-5)
            self.stable=0


def cause(net,remux,timing,audio_moved,empty,decoder=False):
    """Classify a stall from process status and playback signals without exposing log text."""
    if net not in (None,0,23):return 'Network transfer failed'
    if decoder:return 'Decoder error'
    if remux not in (None,0):return 'Stream conversion stopped'
    if remux is not None or net is not None:return 'Connection closed'
    if timing:return 'Timing discontinuity'
    if audio_moved:return 'Video stalled while audio continued'
    if empty:return 'Buffer depleted'
    return 'Video clock stopped'


class Signal:
    def __init__(self):
        self.since={};self.last_image=None;self.last_audio=None

    def check(self,p,now):
        checks={}
        signature=p.signature
        fresh=now-p.sampled<2 and signature>=0
        if p.prefs['black']:checks['Black screen']=fresh and signature==0
        if p.prefs['freeze']:
            checks['Frozen picture']=fresh and signature>0 and signature==self.last_image
        self.last_image=signature if fresh else None
        if p.prefs['audio_loss']:
            pts=p.get('audio-pts')
            try:
                meta=json.loads(p.text('af-metadata/relay'))
                silent=float(meta['lavfi.astats.Overall.Peak_level'])<-65
            except (TypeError,KeyError,ValueError):silent=False
            checks['Audio lost']=(p.text('aid')!='no' and not p.prefs['muted']
                and p.prefs['volume']>0 and (silent or pts<0 or pts==self.last_audio))
            self.last_audio=pts
        self.since={k:self.since.get(k,now) for k,v in checks.items() if v}
        return next((k for k,t in self.since.items() if now-t>=p.prefs['detect_seconds']),None)


class Recovery:
    def recovery_event(self,reason):
        self.incidents+=1
        if hasattr(self,'drops'):
            self.drops.frame_total+=max(0,self.player.frames-self.drops.frame_base)
            self.drops.frame_base=self.player.frames
        self.event(reason)
        if self.capture:
            self.capture['item']['failure']=reason
            self.finish_recording(True,transient=True)
        self.recovery_note(reason)

    def recall_buffer(self,base):
        if not self.playing:return 0
        item=self.state.execute('select target from buffer_memory where k=? and base=?',
                                (self.playing[0],base)).fetchone()
        return item[0] if item else 0

    def remember_buffer(self,base,target):
        if not self.playing:return
        with self.state:
            self.state.execute('insert or replace into buffer_memory values(?,?,?)',(self.playing[0],base,target))

    def recovery_note(self,reason):
        self.log_notice("Recovery",reason)
        entries=self.read('recovery_log',[])
        name=self.playing[1] if self.playing else 'Live TV'
        self.write('recovery_log',[[time.time(),name,reason],*entries[:99]])
        self.notice.set_text(reason+'   ·   '+name)
        self.flash(reason)

    def recovery_history(self):
        d,p=self.dialog('Recovery history',620,510)
        summary=label('','muted',True)
        def refresh():
            n=self.state.execute('select count(*) from buffer_memory where target>base').fetchone()[0]
            summary.set_text(f'{n} learned buffers   ·   '+(f'Current target {self.player.target}s' if self.playing else 'Idle'))
        def reset():
            with self.state:self.state.execute('delete from buffer_memory')
            if self.playing:self.player.reset_plan()
            refresh()
        refresh()
        p.append(add(box(False,6),summary,button('Reset learned buffers',reset)))
        items=box(True,9)
        for t,name,reason in self.read('recovery_log',[]):
            detail=label(time.strftime('%d %b %H:%M:%S',time.localtime(t))+'   ·   '+reason,'muted',True)
            detail.set_tooltip_text(reason)
            items.append(add(box(True,3),label(name,'channel',True),detail))
        if not items.get_first_child():items.append(label('No interruptions recorded.','muted'))
        add(p,scroll(items),button('Clear history',lambda:(self.write('recovery_log',[]),d.close())))
        d.present()
