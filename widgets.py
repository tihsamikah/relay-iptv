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
    return w
def add(b,*items):
    for w in items:b.append(w)
    return b
def scroll(w):
    s=Gtk.ScrolledWindow(vexpand=True,hscrollbar_policy=Gtk.PolicyType.NEVER)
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
        self.jobs=queue.LifoQueue(180)
        self.failed={};self.lock=threading.Lock();self.downloads=0
        for _ in range(4):background(self.worker)
    def image(self,url,name):
        initial=style(label((name or '?')[0].upper()),'initial')
        initial.set_xalign(.5)
        frame=Gtk.Box(hexpand=False,width_request=40,height_request=36,valign=Gtk.Align.CENTER,halign=Gtk.Align.CENTER)
        initial.set_hexpand(True);frame.append(initial)
        if url.startswith(('https://','http://')):
            try:self.jobs.put_nowait((frame,url))
            except queue.Full:pass
        return frame
    def trim(self):
        files=[]
        for f in self.root.glob('*.png'):
            with contextlib.suppress(OSError):files.append((f.stat().st_mtime,f))
        for _,f in sorted(files)[:-3000]:
            with contextlib.suppress(OSError):f.unlink()
    def worker(self):
        while True:
            widget,url=self.jobs.get()
            try:
                key=hashlib.sha256(url.encode()).hexdigest()
                path=self.root/(key+'.png')
                if self.failed.get(key,0)>time.time():continue
                if not path.exists() or time.time()-path.stat().st_mtime>604800:
                    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Relay/0.2'}),timeout=5) as response:
                        data=response.read(1048577)
                    if len(data)>1048576 or not data.startswith((b'\x89PNG',b'\xff\xd8',b'RIFF',b'GIF8')):raise ValueError()
                    loader=GdkPixbuf.PixbufLoader.new()
                    loader.set_size(72,72)
                    loader.connect('size-prepared',lambda obj,w,h:obj.set_size(max(1,round(72*w/max(w,h))),max(1,round(72*h/max(w,h)))))
                    loader.write(data);loader.close()
                    pix=loader.get_pixbuf()
                    tmp=path.with_suffix('.'+str(threading.get_ident()))
                    pix.savev(str(tmp),'png',[],[]);os.replace(tmp,path)
                    with self.lock:
                        self.downloads+=1
                        if self.downloads%200==1:self.trim()
                later(self.apply,widget,path)
            except Exception:
                self.failed[key]=time.time()+900
                if len(self.failed)>6000:self.failed.clear()
            finally:
                widget=None
    @staticmethod
    def apply(widget,path):
        if widget.get_root() is None:return
        img=Gtk.Image.new_from_file(str(path));img.set_pixel_size(36)
        widget.remove(widget.get_first_child());widget.append(img)

def timeline(start,shows=None):
    header=shows is None
    area=Gtk.DrawingArea(hexpand=True,content_height=28 if header else 48)
    def fmt(t):return time.strftime('%H:%M',time.localtime(t))
    if not header and shows:area.set_tooltip_text('\n'.join(f'{fmt(a)} – {fmt(b)}   {title}' for title,a,b in shows))
    def draw(widget,cr,width,height):
        layout=PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription('Sans 10'))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        def text(x,y,w,t,c):
            if w<10:return
            layout.set_text(t,-1);layout.set_width(int(w*Pango.SCALE));layout.set_single_paragraph_mode(True)
            cr.set_source_rgb(*c);cr.move_to(x,y);PangoCairo.show_layout(cr,layout)
        dim=(.65,.70,.80);now=time.time()
        for n in range(4):
            x=n*width/4
            cr.set_source_rgb(.19,.21,.27);cr.rectangle(x,0,1,height);cr.fill()
            if header:text(x+6,4,width/4-8,fmt(start+n*1800),dim)
        if header:return
        if not shows:text(10,14,width-14,'No listing',dim)
        for title,a,b in shows:
            x=max(0,(a-start)*width/7200);right=min(width,(b-start)*width/7200)
            if right-x<2:continue
            active=a<=now<b
            cr.set_source_rgb(*((.28,.23,.51) if active else (.15,.17,.23)))
            cr.rectangle(x+1,1,right-x-2,height-2);cr.fill()
            text(x+7,4,right-x-12,title,(.97,.96,1))
            text(x+7,24,right-x-12,fmt(a)+' – '+fmt(b),dim)
        x=(now-start)*width/7200
        cr.set_source_rgb(.42,.92,.77);cr.rectangle(x,0,2,height);cr.fill()
    area.set_draw_func(draw)
    return area
