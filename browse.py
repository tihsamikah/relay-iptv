# SPDX-License-Identifier: GPL-3.0-or-later
"""Saved channel views, selection, library changes and interface controls."""
import contextlib
import json
from gi.repository import Gtk,Gdk,GLib
import insights
from library import db,by_key,info,selection,SIZE
from widgets import add,box,label,button,scroll,style,background,later
from station import clear


class Browse:
    def init_browse(self):
        self.marked={};self.anchor=None;self.mark_mode=False;self.tried=set();self.breaks=[]
        self.primary=None;self.change_counts={}
        self.bulk_btn=button('Select',self.select_toggle,'','Click rows to select. Ctrl or Shift also selects multiple channels.')
        self.filters_btn=button('Filters',self.filters_dialog,'','Saved searches by quality, language, country and keywords')
        self.changes_btn=button('Changes',self.changes_dialog)
        self.batch_btn=button('Edit selected',self.edit_marked,'primary')
        self.batch_btn.set_visible(False)
        self.jump=Gtk.SpinButton.new_with_range(1,1,1)
        self.jump.set_width_chars(3);self.jump.set_tooltip_text('Go to page')
        self.jump.connect('value-changed',lambda w:self.update(w.get_value_as_int()-1) if w.get_value_as_int()!=self.page+1 else None)
        self.css_extra=Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(),self.css_extra,850)
        self.appearance()
        GLib.timeout_add_seconds(15,self.remind)
        later(self.remind)

    def appearance(self):
        self.logos.disk=self.prefs['disk_logos']
        scale=self.prefs['scale']/100
        size=round(self.prefs['font']*scale)
        css=f'window, .main, .channel {{font-size:{size}px;}} .main .muted {{font-size:{max(size-2,10)}px;}}'
        if self.prefs['theme']==1:
            css+='window,.main,.side,.footer,list,stack,viewport,list > row,stacksidebar,stacksidebar row {background:black;}'
            css+='list > row:hover,stacksidebar row:hover {background:#1e222e;} list > row.on,list > row.picked {background:#26243d;}'
        if self.prefs['theme']==2:
            css+='''window,.main,list,stack,viewport,scrolledwindow,scrollbar,listview,spinbutton text {background:#f8f9fc;color:#19233a;}
            list > row, listview > row, stacksidebar, stacksidebar row {
                background:#f8f9fc;color:#19233a;border-color:#dce1ed;box-shadow:none;}
            stacksidebar row label {color:#19233a;}
            stacksidebar row:selected label {color:white;}
            list > row:hover,listview > row:hover,stacksidebar row:hover {background:#e9edfb;}
            list > row.on,list > row.picked,listview > row:selected {background:#dfe6fc;}
            separator,paned > separator {background:#d4daea;}
            .side,.footer,.recordcard {border-color:#d4daea;}
            .initial {background:#e3e7fc;color:#493e89;}
            .recordcard {background:#ffffff;}
            .editor-error,.recording {color:#ac3244;}
            scrollbar slider {background:#959db3;} spinbutton text {color:#20294a;}
            .side,.footer {background:#eef1fa;color:#19233a;}
            button,entry,spinbutton,dropdown {background:#fff;color:#20294a;caret-color:#20294a;border-color:#c8cfe3;}
            button:hover,button.flat:hover,button.nav:hover {background:#dfe6fc;}
            .muted,.num,.cap,.play,button.quick {color:#526080;}
            spinbutton button,spinbutton text,spinbutton entry {color:#20294a;background:#ffffff;}
            button.quick:hover {background:#e7e9f5;}
            .live {color:#086450;} .star {color:#945600;}
            .hud,.hud button,.hud .muted,.hud .num,.hud .cap {color:white;}
            .hud button {background:#292e40;} .hud.information {background:#121520;} .hud viewport,.hud scrolledwindow {background:transparent;color:white;} .hud .live {color:#86ead1;}'''
        # GTK themes can paint the calendar grid and popover separately.
        surface=('#191c25','#000000','#ffffff')[self.prefs['theme']]
        ink,dim,edge=('#19233a','#526080','#c8cfe3') if self.prefs['theme']==2 else ('#f0f1fa','#a5acc1','#434959')
        css+=f"""
        calendar,calendar grid,calendar header,popover contents,popover modelbutton,
        dropdown popover listview,dropdown popover row,searchentry {{
            background:{surface};color:{ink};border-color:{edge};}}
        calendar {{padding:8px;border:1px solid {edge};border-radius:10px;}}
        calendar label {{color:{ink};}}
        calendar label.other-month,calendar label.day-number.other-month {{color:{dim};opacity:.76;}}
        calendar label.today {{outline:1px solid {dim};outline-offset:-1px;}}
        calendar label,calendar button {{padding:4px;}}
        popover modelbutton:hover,dropdown popover row:hover {{background:alpha({ink},.12);}}
        """
        accent=['#7459dc','#1867bf','#087361','#b23466'][self.prefs['accent']]
        css+=f'''button.primary,button.active,button:checked,stackswitcher button:checked,
        calendar label:selected,calendar label.day-number:selected,dropdown popover row:selected,stacksidebar row:selected,scale highlight,switch:checked {{background:{accent};color:white;}}
        button.primary:hover,button.active:hover {{background:shade({accent},1.12);}}
        entry:focus-within {{border-color:{accent};}}
        button,entry {{padding:{round(7*scale)}px {round(12*scale)}px;}}
        button.compact,button.quick {{padding:2px 4px;}}
        .title {{font-size:{round(25*scale)}px;}} .cap {{font-size:{round(11*scale)}px;}}
        .muted,.num {{font-size:{round(12*scale)}px;}}'''
        css+=f'''
        switch {{background:{'#acb9cf' if self.prefs['theme']==2 else '#535b70'};border:1px solid {dim};border-radius:18px;min-width:48px;min-height:24px;}}
        switch:checked {{background:{accent};border-color:{accent};}}
        switch slider,switch:checked slider {{background:white;border:1px solid #596580;border-radius:50%;min-width:22px;min-height:22px;}}
        switch:hover {{outline:2px solid {accent};outline-offset:2px;}}
        .overguide {{background:alpha({surface},{self.prefs['guide_opacity']/100});border:1px solid {edge};border-radius:14px;padding:16px;color:{ink};}}
        .overguide .epg-line {{background:transparent;}}
        .overguide button.current {{background:{accent};color:white;}}
        .overguide button.current label {{color:white;}}
        .brand {{font-size:19px;}}
        .title link,.title link:visited {{color:{ink};text-decoration-line:none;}}
        .title link:hover,.title link:focus {{color:{accent if self.prefs['theme']==2 else '#b8aaff'};text-decoration-line:underline;}}
        tooltip,tooltip.background,tooltip label {{background:#11141c;color:#fff;}}
        tooltip.background {{padding:{round(7*scale)}px {round(10*scale)}px;border:1px solid #505875;border-radius:8px;}}
        button.nav.active,button.nav.active:hover,button.nav.active:focus {{background:{accent};color:white;}}
        button.nav.active label,button.nav.active .num,button.nav.active .play {{color:white;}}
        dropdown > button > box > stack,dropdown > button stack > row,
        dropdown > button stack > row:hover,dropdown > button stack > row:selected,
        dropdown > button stack > row label,dropdown > button stack > listitem {{
            background:transparent;color:inherit;border:none;box-shadow:none;}}
        dropdown > button:hover {{background:shade({surface},{.93 if self.prefs['theme']==2 else 1.5});color:{ink};}}
        dropdown > button:checked,dropdown > button:checked label {{background:{accent};color:white;}}
        button:focus-visible,row:focus-visible,dropdown > button:focus-visible,entry:focus-visible,switch:focus-visible {{outline:2px solid {accent};outline-offset:-2px;}}
        '''
        self.css_extra.load_from_string(css)

    def changes_dialog(self):
        d,p=self.dialog('Playlist changes',595,520)
        counts=self.change_counts
        if not counts:
            p.append(label('No changes recorded since the last comparable update.','muted'))
            d.present();return
        combo=Gtk.DropDown.new_from_strings([f'{k}  ·  {v:,}' for k,v in counts.items()])
        items=box(True,4)
        def draw(page=0):
            clear(items)
            kind=list(counts)[combo.get_selected()]
            if kind in ('Added','Changed'):
                items.append(button('Browse these channels',lambda:(d.close(),self.choose(kind)),'primary'))
            if page:items.append(button('Previous',lambda:draw(page-1)))
            with contextlib.closing(db('channels')) as c:
                for name,group in c.execute('select name,g from changes where kind=? order by name limit 80 offset ?',(kind,80*page)):
                    items.append(add(box(False,8),label(name,'channel',True),label(group,'muted',True)))
            if counts[kind]>80*(page+1):items.append(button('More',lambda:draw(page+1)))
        combo.connect('notify::selected',lambda *_:draw())
        add(p,combo,scroll(items));draw();d.present()

    def filters_dialog(self):
        d,p=self.dialog('Channel filters',520,575)
        name=Gtk.Entry(placeholder_text='Name this filter to save it',max_length=80)
        quality=Gtk.DropDown.new_from_strings(list(insights.QUALITIES))
        fields={}
        add(p,label('Match provider labels and metadata, without opening streams.','muted'),name,
            add(box(False,8),label('Quality','channel',True),quality))
        for key,example in [('country','UK'),('language','English'),('include','sports'),('exclude','replay')]:
            fields[key]=Gtk.Entry(placeholder_text=example,hexpand=True,max_length=200)
            title=label(key.title());title.set_size_request(100,-1)
            p.append(add(box(False,8),title,fields[key]))
        p.append(label('All included words must match. Any excluded word hides a result.','muted'))
        p.append(label('Leaving the name empty replaces Quick filter.','muted'))
        saved=box(True,3)
        def apply():
            n=name.get_text().strip() or 'Quick filter'
            params={k:w.get_text().strip() for k,w in fields.items()}
            params['quality']=insights.QUALITIES[quality.get_selected()]
            with self.state:self.state.execute('insert or replace into filters values(?,?)',(n,json.dumps(params)))
            d.close();self.choose('Filter',n)
        def load(n,params):
            name.set_text(n)
            quality.set_selected(insights.QUALITIES.index(params['quality']))
            for k,w in fields.items():w.set_text(params[k])
        def remove(n):
            with self.state:self.state.execute('delete from filters where name=?',(n,))
            if self.mode=='Filter' and self.group==n:self.choose('All channels')
            draw()
        def draw():
            clear(saved)
            for n,params in self.state.execute('select name,params from filters order by name collate nocase'):
                b=button('',lambda x=n:(d.close(),self.choose('Filter',x)),'flat')
                b.set_child(label(n,'channel',True));b.set_hexpand(True)
                saved.append(add(box(False,4),b,button('Edit',lambda x=n,v=params:load(x,json.loads(v)),'flat'),
                                 button('Delete',lambda x=n:remove(x),'flat')))
                if self.mode=='Filter' and n==self.group:load(n,json.loads(params))
        add(p,add(box(False,8),button('Clear filter',lambda:(d.close(),self.choose('All channels'))),
                  label('','',True),button('Save & apply',apply,'primary')),label('SAVED FILTERS','cap'),scroll(saved))
        draw();d.present()

    def select_toggle(self):
        self.mark_mode=not self.mark_mode
        if not self.mark_mode:self.marked.clear();self.anchor=None
        self.sync_marks()

    def sync_marks(self):
        self.batch_btn.set_visible(bool(self.marked))
        self.batch_btn.set_label(f'Edit {len(self.marked)}')
        self.bulk_btn.set_label('Done' if self.mark_mode else 'Select')
        for i,row in enumerate(self.rows):
            line=self.list.get_row_at_index(i)
            if not line:continue
            if row[0] in self.marked:line.add_css_class('picked')
            else:line.remove_css_class('picked')

    def mark(self,row,extend=False):
        if row not in self.rows:return
        self.mark_mode=True
        i=self.rows.index(row)
        if extend and self.anchor is not None:
            a,b=sorted([self.anchor,i])
            for r in self.rows[a:b+1]:self.marked[r[0]]=r[1]
        elif row[0] in self.marked:del self.marked[row[0]]
        else:self.marked[row[0]]=row[1]
        self.anchor=i
        self.sync_marks()

    def row_clicks(self,line,row):
        gesture=Gtk.GestureClick(button=0)
        gesture.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        def pressed(ctrl,n,x,y):
            if ctrl.get_current_button()==3:
                if isinstance(line.pick(x,y,Gtk.PickFlags.DEFAULT),Gtk.DrawingArea):return
                ctrl.set_state(Gtk.EventSequenceState.CLAIMED)
                self.context_menu(line,row,x,y)
            elif ctrl.get_current_button()==1:
                flags=ctrl.get_current_event_state()
                if flags&(Gdk.ModifierType.SHIFT_MASK|Gdk.ModifierType.CONTROL_MASK):
                    ctrl.set_state(Gtk.EventSequenceState.CLAIMED)
                    self.mark(row,flags&Gdk.ModifierType.SHIFT_MASK)
        gesture.connect('pressed',pressed);line.add_controller(gesture)

    def context_menu(self,line,row,x,y):
        menu=Gtk.Popover()
        menu.set_parent(line)
        r=Gdk.Rectangle();r.x=int(x);r.y=int(y);r.width=r.height=1
        menu.set_pointing_to(r)
        panel=box(True,2,5)
        def run(fn):
            menu.popdown();later(fn,row)
        for name,fn in [('Play',self.play),('Channel versions',self.versions),('Assign EPG',self.listings),('Alternative streams',self.alternatives),
                        ('Favourite lists',self.fav_menu),('Channel number',self.set_number),('Channel logo',self.logo_manager),('Select',self.mark),('Add to group',self.manage),('Hide / show',lambda item:self.hide_item('Channel',item[0],item[1]))]:
            item=button(name,lambda action=fn:run(action),'flat')
            item.set_tooltip_text(name+' · '+row[1])
            panel.append(item)
        menu.connect('closed',lambda w:w.unparent() if w.get_parent() else None)
        menu.set_child(panel);menu.popup()

    def edit_marked(self):
        d,p=self.dialog(f'Edit {len(self.marked)} channels',490)
        choice=Gtk.DropDown.new_from_strings(['Add to group','Hide','Show','Rename','Move to top'])
        one=Gtk.Entry(placeholder_text='Existing or new custom group')
        two=Gtk.Entry(placeholder_text='Replacement text')
        note=label('','muted',True)
        def adjust(*_):
            action=choice.get_selected()
            one.set_visible(action in (0,3));two.set_visible(action==3)
            one.set_placeholder_text('Text to find' if action==3 else 'Existing or new custom group')
            note.set_text('Only the selected channels will change.')
        def save():
            action=choice.get_selected();text=one.get_text().strip()
            if action in (0,3) and not text:note.set_text('Enter a value first.');return
            if action==4:
                d.close();self.move_channels(list(self.marked));return
            with self.state:
                if action==0:
                    self.state.execute('insert or ignore into collections values(?)',(text,))
                    self.state.executemany('insert or ignore into members values(?,?)',[(text,k) for k in self.marked])
                elif action==3:
                    edits=[(k,title.replace(text,two.get_text()).strip()) for k,title in self.marked.items() if text in title]
                    if not edits or not all(v for k,v in edits):note.set_text('No matches or a resulting name would be empty.');return
                    self.state.executemany('insert or replace into aliases values(?,?)',edits)
                else:
                    sql='insert or ignore into excluded values(?)' if action==1 else 'delete from excluded where k=?'
                    self.state.executemany(sql,[(k,) for k in self.marked])
            d.close();self.select_toggle();self.reload_edits()
        choice.connect('notify::selected',adjust)
        add(p,choice,one,two,note,add(box(False,5),label('','',True),button('Cancel',d.close),button('Apply',save,'primary')))
        adjust();d.present()

    def go_playing(self):
        if not self.playing:return
        key=self.playing[0]
        with contextlib.closing(db('channels')) as c:
            _,sql,order,args=selection(c,'All channels',None,'')
            index=next((n for n,(k,) in enumerate(c.execute('select ch.k'+sql+order,args)) if k==key),None)
        self.seek_key=key
        self.choose('All channels' if index is not None else 'Recent',None,'',(index or 0)//SIZE)

    def count_visibility(self):
        if not self.loaded:return
        self.count_id=getattr(self,'count_id',0)+1
        seq=self.count_id
        def apply(n,total):
            if seq==self.count_id:
                self.summary.set_text(f'{n:,} visible   ·   {total-n:,} hidden   ·   {total:,} total   ·   {len(self.groups):,} groups')
        def run():
            with contextlib.closing(db('channels')) as c:
                _,sql,_,args=selection(c,'All channels',None,'')
                n=c.execute('select count(*)'+sql,args).fetchone()[0]
                total=c.execute('select total from info').fetchone()[0]
            later(apply,n,total)
        background(run)
