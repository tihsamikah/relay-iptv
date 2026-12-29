"""Optional signal checks are local and independent of provider requests."""
import json
import time
from widgets import add,box,button,label,scroll

REASONS=('Video clock stopped','Connection closed','Frozen picture','Black screen','Audio lost')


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
        self.log_notice("Recovery",reason)
        entries=self.read('recovery_log',[])
        name=self.playing[1] if self.playing else 'Live TV'
        self.write('recovery_log',[[time.time(),name,reason],*entries[:99]])
        self.event(reason)
        self.notice.set_text(reason+'   ·   '+name)
        self.flash(reason)
        if self.capture:self.finish_recording(True)

    def recovery_history(self):
        d,p=self.dialog('Recovery history',540,480)
        items=box(True,9)
        for t,name,reason in self.read('recovery_log',[]):
            items.append(add(box(True,3),label(name,'channel',True),
                label(time.strftime('%d %b %H:%M:%S',time.localtime(t))+'   ·   '+reason,'muted',True)))
        if not items.get_first_child():items.append(label('No interruptions recorded.','muted'))
        add(p,scroll(items),button('Clear history',lambda:(self.write('recovery_log',[]),d.close())))
        d.present()
