# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared GTK constructors, main-loop dispatch, timeline rendering and logo loading."""
from collections import OrderedDict
import os,time,hashlib,queue,threading,weakref,urllib.request,contextlib
import gi
gi.require_version('GdkPixbuf','2.0')
gi.require_version('PangoCairo','1.0')
from gi.repository import Gtk,GLib,Gdk,GdkPixbuf,Pango,PangoCairo
from library import ROOT

def box(vertical=False,gap=0,pad=0):
    b=Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,spacing=gap)
    for edge in ('top','bottom','start','end'):getattr(b,'set_margin_'+edge)(pad)
    return b
def style(w,*classes):
    for s in classes:
        if s:w.add_css_class(s)
    return w
def label(s='',cls='',grow=False):
    w=style(Gtk.Label(label=s,xalign=0,hexpand=grow),cls)
    if grow:w.set_ellipsize(Pango.EllipsizeMode.END);w.set_width_chars(1)
    return w
def button(s,fn,cls='',tip=''):
    w=style(Gtk.Button(label=s,valign=Gtk.Align.CENTER),cls)
    w.connect('clicked',lambda *_:fn())
    if tip:w.set_tooltip_text(tip)
    elif s in ('‹','›','✎','↻','★','☆','×'):
        w.set_tooltip_text({'‹':'Previous','›':'Next','✎':'Edit','↻':'Refresh','★':'Remove favourite','☆':'Add favourite','×':'Close'}[s])
    return w
def add(b,*items):
    for w in items:b.append(w)
    return b
def scroll(w):
    s=Gtk.ScrolledWindow(overlay_scrolling=False,vexpand=True,hscrollbar_policy=Gtk.PolicyType.NEVER)
    w.set_margin_end(14)
    s.set_child(w)
    return s
def later(fn,*args):
    def call():fn(*args);return False
    GLib.idle_add(call)
def background(fn):
    threading.Thread(target=fn,daemon=True).start()

class Logos:
    def __init__(self):
        self.root=ROOT/'logos';self.root.mkdir(exist_ok=True,mode=0o700)
        self.memory=OrderedDict();self.disk=False;self.epoch=0
        self.jobs=queue.LifoQueue(180);self.waiting={}
        self.failed={};self.lock=threading.Lock();self.downloads=0
        for _ in range(4):background(self.worker)
    def image(self,url,name,size=36):
        initial=style(label((name or '?')[0].upper()),'initial')
        initial.set_xalign(.5)
        frame=Gtk.Box(hexpand=False,width_request=size+4,height_request=size,valign=Gtk.Align.CENTER,halign=Gtk.Align.CENTER)
        frame.img_size=size
        initial.set_hexpand(True);frame.append(initial)
        if url.startswith(('https://','http://')):
            key=self.key(url)
            with self.lock:
                pix=self.memory.get(key)
                if pix:self.memory.move_to_end(key)
            if pix:
                img=Gtk.Image.new_from_pixbuf(pix);img.set_pixel_size(size)
                frame.remove(initial);frame.append(img);return frame
            # Multiple versions often use the same badge. Share the download.
            task=(url,self.epoch)
            if task in self.waiting:
                self.waiting[task].append(weakref.ref(frame))
            else:
                try:self.jobs.put_nowait(task)
                except queue.Full:return frame
                self.waiting[task]=[weakref.ref(frame)]
        return frame
    @staticmethod
    def key(url):
        return hashlib.sha256(url.encode()).hexdigest()
    def forget(self,url):
        key=self.key(url)
        self.memory.pop(key,None);self.failed.pop(key,None)
        with contextlib.suppress(OSError):(self.root/(key+'.png')).unlink()
    def clear_cache(self):
        with self.lock:
            self.epoch+=1;self.memory.clear();self.failed.clear()
            for path in self.root.glob('*.png'):
                with contextlib.suppress(OSError):path.unlink()
    def trim(self):
        files=[]
        for f in self.root.glob('*.png'):
            with contextlib.suppress(OSError):files.append((f.stat().st_mtime,f))
        for _,f in sorted(files)[:-3000]:
            with contextlib.suppress(OSError):f.unlink()
    def worker(self):
        while True:
            url,epoch=self.jobs.get()
            pix=None
            try:
                key=hashlib.sha256(url.encode()).hexdigest()
                path=self.root/(key+'.png')
                if self.failed.get(key,0)>time.time():continue
                if epoch!=self.epoch:continue
                if not self.disk or not path.exists() or time.time()-path.stat().st_mtime>604800:
                    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Relay/0.2'}),timeout=5) as response:
                        data=response.read(1048577)
                    if len(data)>1048576 or not data.startswith((b'\x89PNG',b'\xff\xd8',b'RIFF',b'GIF8')):raise ValueError()
                    loader=GdkPixbuf.PixbufLoader.new()
                    loader.set_size(72,72)
                    loader.connect('size-prepared',lambda obj,w,h:obj.set_size(max(1,round(72*w/max(w,h))),max(1,round(72*h/max(w,h)))))
                    loader.write(data);loader.close()
                    pix=loader.get_pixbuf()
                    with self.lock:
                        if epoch!=self.epoch:continue
                        if self.disk:
                            tmp=path.with_suffix('.'+str(threading.get_ident()))
                            pix.savev(str(tmp),'png',[],[]);os.replace(tmp,path)
                            self.downloads+=1
                    if self.disk and self.downloads%200==1:self.trim()
                else:pix=GdkPixbuf.Pixbuf.new_from_file(str(path))
                with self.lock:
                    if epoch!=self.epoch:continue
                    if len(self.memory)>=512 and key not in self.memory:self.memory.popitem(last=False)
                    self.memory[key]=pix

            except Exception:
                pix=None
                self.failed[key]=time.time()+900
                if len(self.failed)>6000:self.failed.clear()
            finally:
                later(self.deliver,url,epoch,pix)
    def deliver(self,url,epoch,pix):
        frames=self.waiting.pop((url,epoch),[])
        if not pix or epoch!=self.epoch:return
        for ref in frames:
            widget=ref()
            if widget is not None:self.apply(widget,pix)
    @staticmethod
    def apply(widget,pix):
        if widget.get_root() is None:return
        img=Gtk.Image.new_from_pixbuf(pix);img.set_pixel_size(widget.img_size)
        widget.remove(widget.get_first_child());widget.append(img)

def timeline_slots(shows,start,span):
    """Give each visible interval one owner without trimming recording times."""
    cursor=start
    end=start+span
    # Keep the earlier listing on overlaps. For simultaneous starts prefer
    # descriptive names over numeric placeholders, then retain feed order.
    for show in sorted(shows,key=lambda s:(s[1],s[0].strip().isdigit())):
        left=max(cursor,show[1])
        right=min(end,show[2])
        if left<right:
            yield left,right,show
            cursor=right
        if cursor>=end:break


def timeline(start,shows=None,span=7200,details=None,stars=(),schedule=None,badges=None,*,light=False,overlay=False):
    header=shows is None
    slots=list(timeline_slots(shows or (),start,span))
    shows=[row for _,_,row in slots]
    area=Gtk.DrawingArea(hexpand=True,content_height=28 if header else 48)
    def fmt(t):return time.strftime('%H:%M',time.localtime(t))
    if details:
        def pressed(ctrl,count,x,y):
            if ctrl.get_current_event_state()&(Gdk.ModifierType.CONTROL_MASK|Gdk.ModifierType.SHIFT_MASK):return
            ctrl.set_state(Gtk.EventSequenceState.CLAIMED)
            t=start+x*span/max(1,area.get_width())
            entry=next((row for left,right,row in slots if left<=t<right),None)
            if ctrl.get_current_button()==3 and schedule and entry:schedule(entry)
            else:details(entry)
        gesture=Gtk.GestureClick(button=0)
        gesture.connect('pressed',pressed);area.add_controller(gesture)
        area.set_cursor_from_name('pointer')
    selected=0
    if overlay and details:
        area.set_focusable(True)
        def key_press(_,key,code,state):
            nonlocal selected
            if key in (Gdk.KEY_Return,Gdk.KEY_KP_Enter):
                details(shows[selected] if shows else None)
                return True
            if key in (Gdk.KEY_Left,Gdk.KEY_Right) and shows:
                selected=max(0,min(len(shows)-1,selected+(1 if key==Gdk.KEY_Right else -1)))
                area.queue_draw();return True
            return False
        keys=Gtk.EventControllerKey()
        keys.connect('key-pressed',key_press);area.add_controller(keys)
        area.connect('notify::has-focus',lambda *_:area.queue_draw())
    if not header and shows:area.set_tooltip_text('\n'.join(f'{fmt(a)} – {fmt(b)}   {title}' for title,a,b,*meta in shows))
    def draw(widget,cr,width,height):
        layout=PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription('Sans 10'))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        def text(x,y,w,t,c):
            if w<10:return
            layout.set_text(t,-1);layout.set_width(int(w*Pango.SCALE));layout.set_single_paragraph_mode(True)
            cr.set_source_rgb(*c);cr.move_to(x,y);PangoCairo.show_layout(cr,layout)
        now=time.time()
        dim=(.26,.32,.44) if light else (.65,.70,.80)
        ink=(.10,.14,.23) if light else (.97,.96,1)
        grid=(.80,.83,.90) if light else (.19,.21,.27)
        marker=(.00,.47,.38) if light else (.42,.92,.77)
        for n in range(4):
            x=n*width/4
            cr.set_source_rgb(*grid);cr.rectangle(x,0,1,height);cr.fill()
            if header:text(x+6,4,width/4-8,fmt(start+n*span/4),dim)
        if header:
            x=(now-start)*width/span
            cr.set_source_rgb(*marker);cr.rectangle(x,0,3,height);cr.fill();return
        if not shows:text(10,14,width-14,'No listing  ·  Assign EPG',dim)
        for index,(left,stop,(title,a,b,*meta)) in enumerate(slots):
            x=(left-start)*width/span;right=(stop-start)*width/span
            if right-x<2:continue
            active=left<=now<stop
            cat=meta[1].casefold() if len(meta)>1 else ''
            color=(.90,.92,.97) if light else (.15,.17,.23)
            for terms,pale,dark in [
                (('sport','football'),(.81,.94,.89),(.09,.30,.25)),
                (('film','movie'),(.97,.87,.93),(.33,.18,.29)),
                (('news',),(.83,.90,1),(.12,.23,.40)),
                (('kid','child'),(1,.92,.76),(.36,.26,.1))]:
                if any(t in cat for t in terms):
                    color=pale if light else dark
                    break
            if active and not cat:color=(.86,.83,1) if light else (.28,.23,.51)
            cr.set_source_rgba(*color,.65 if overlay else 1)
            cr.rectangle(x+1,1,right-x-2,height-2);cr.fill()
            if overlay and area.has_focus() and index==selected:
                cr.set_source_rgb(*marker);cr.set_line_width(3)
                cr.rectangle(x+2,2,max(1,right-x-4),height-4);cr.stroke()
            text(x+7,4,right-x-12,(badges(title,a,b) if badges else '')+('★  ' if title.casefold() in stars else '')+title,ink)
            text(x+7,24,right-x-12,fmt(a)+' – '+fmt(b),dim)
        x=(now-start)*width/span
        cr.set_source_rgb(*marker);cr.rectangle(x,0,3,height);cr.fill()
    area.set_draw_func(draw)
    return area
