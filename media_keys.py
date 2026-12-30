# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional MPRIS on the local session bus. Never accept a URI or expose provider data."""
from gi.repository import Gio,GLib

BASE='org.mpris.MediaPlayer2'
NAME=BASE+'.RelayIPTV'
PLAYER=BASE+'.Player'
PATH='/org/mpris/MediaPlayer2'
V=GLib.Variant
ROOT={'CanQuit':False,'CanRaise':True,'HasTrackList':False,'Identity':'Relay IPTV',
      'DesktopEntry':'io.local.RelayIPTV','SupportedUriSchemes':[],'SupportedMimeTypes':[]}
PROPS={'PlaybackStatus':'Stopped','Rate':1.,'MinimumRate':1.,'MaximumRate':1.,
       'Volume':1.,'Metadata':{},'Position':0,'CanGoNext':False,'CanGoPrevious':False,
       'CanPlay':False,'CanPause':False,'CanSeek':False,'CanControl':True}
TYPES={bool:'b',str:'s',list:'as',float:'d',int:'x',dict:'a{sv}'}


def interface(name,props,methods):
    spec=f'<interface name="{name}">'
    for key,value in props.items():
        access='readwrite' if key in ('Volume','Rate') else 'read'
        spec+=f'<property name="{key}" type="{TYPES[type(value)]}" access="{access}"/>'
    for key in methods:
        args={'Seek':'x','SetPosition':'ox','OpenUri':'s'}.get(key,'')
        spec+=f'<method name="{key}">'+''.join(f'<arg type="{t}" direction="in"/>' for t in args)+'</method>'
    return spec+'</interface>'


BUS_XML='<node>'+interface(BASE,ROOT,['Raise','Quit'])+interface(PLAYER,PROPS,
    ['Play','Pause','PlayPause','Next','Previous','Stop','Seek','SetPosition','OpenUri'])+'</node>'


class MediaKeys:
    def __init__(self,app):
        self.app=app;self.bus=app.get_dbus_connection()
        self.owner=0;self.ids=[];self.previous={}
        self.node=Gio.DBusNodeInfo.new_for_xml(BUS_XML)
        app.connect('shutdown',lambda *_:self.close())
        self.sync()

    def close(self):
        if self.owner:Gio.bus_unown_name(self.owner)
        for i in self.ids:self.bus.unregister_object(i)
        self.owner=0;self.ids=[];self.previous={}

    def values(self):
        a=self.app
        active=bool(a.playing and a.player.url and not a.player.quiet)
        state=('Paused' if a.player.paused else 'Playing') if active else 'Stopped'
        metadata={'mpris:trackid':V('o',PATH+'/Channel'+str(a.request)),
                  'xesam:title':V('s',a.playing[1] if '://' not in a.playing[1] else 'Live TV')} if active else {}
        return dict(PROPS,PlaybackStatus=state,Metadata=metadata,CanPlay=active,
                    CanPause=active,CanGoNext=active,CanGoPrevious=active,
                    Volume=0. if a.prefs['muted'] else a.prefs['volume']/100)

    def sync(self):
        if not self.bus or not self.app.prefs['media_keys']:
            if self.owner:self.close()
            return
        if not self.owner:
            for iface in self.node.interfaces:
                self.ids.append(self.bus.register_object(PATH,iface,self.call,self.get,self.set))
            self.owner=Gio.bus_own_name_on_connection(self.bus,NAME,Gio.BusNameOwnerFlags.NONE,None,None)
        props=self.values()
        changed={k:V(TYPES[type(v)],v) for k,v in props.items() if v!=self.previous.get(k)}
        if changed:
            self.bus.emit_signal(None,PATH,'org.freedesktop.DBus.Properties','PropertiesChanged',
                                 V('(sa{sv}as)',(PLAYER,changed,[])))
        self.previous=props

    def get(self,bus,sender,path,iface,key):
        value=(ROOT if iface==BASE else self.values())[key]
        return V(TYPES[type(value)],value)

    def set(self,bus,sender,path,iface,key,value):
        if key=='Rate':return value.unpack()==1
        if key!='Volume' or not 0<=value.unpack()<float("inf"):return False
        a=self.app
        if a.prefs['muted'] and value.unpack()>0:a.toggle_mute()
        a.volume.set_value(max(0,min(100,round(100*value.unpack()))))
        self.sync();return True

    def call(self,bus,sender,path,iface,method,args,reply):
        a=self.app
        if method=='Raise':a.win.present()
        elif method in ('Quit','OpenUri'):
            reply.return_dbus_error('org.freedesktop.DBus.Error.NotSupported','Unsupported for live TV')
            return
        elif self.values()['CanPlay']:
            if method=='Stop':a.user_stop()
            elif method in ('Next','Previous'):a.step(1 if method=='Next' else -1)
            elif method=='PlayPause' or (method=='Play' and a.player.paused) or (method=='Pause' and not a.player.paused):a.pause()
        self.sync();reply.return_value(None)
