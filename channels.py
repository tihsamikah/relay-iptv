# SPDX-License-Identifier: GPL-3.0-or-later
"""Stable channel ordering, numbering and local artwork."""
from contextlib import closing
from pathlib import Path
from gi.repository import Gtk,Gdk,GdkPixbuf,GLib,Gio
from widgets import box,add,label,button,scroll,background,later
from library import ROOT,db,selection
from station import clear


def rearrange(keys,moving,before=None):
    wanted=set(moving)
    group=[k for k in keys if k in wanted]
    others=[k for k in keys if k not in wanted]
    if not group or before in wanted:return keys
    pos=others.index(before) if before in others else 0
    return others[:pos]+group+others[pos:]


class Channels:
    def move_channels(self,keys,before=None):
        if self.mode=='Stars':return self.order_favs(keys,before)
        if self.busy or getattr(self,'sorting',False):return
        self.sorting=True
        self.notice.set_text('Saving custom order…')
        def finish(success):
            self.sorting=False
            if success:
                self.prefs.update(sort=3,pin=False)
                self.write('options',self.prefs)
                if self.mark_mode:self.select_toggle()
                self.update(self.page,True)
            self.notice.set_text('Custom order saved   ·   Favourites unpinned' if success else 'Could not save order')
        def work():
            try:
                with closing(db('channels')) as c:
                    _,sql,order,args=selection(c,'Saved',None,'')
                    items=list(dict.fromkeys(k for k, in c.execute('select ch.k'+sql+order,args)))
                with closing(db('settings')) as c,c:
                    new=rearrange(items,keys,before)
                    c.execute('delete from positions')
                    c.executemany('insert into positions values(?,?)',((k,i) for i,k in enumerate(new)))
                later(finish,True)
            except Exception:later(finish,False)
        background(work)

    def channel_drag(self,line,k):
        src=Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        def prepare(*_):
            self.channel_drag_key=k
            return Gdk.ContentProvider.new_for_value(k)
        src.connect('prepare',prepare)
        src.connect('drag-end',lambda *_:setattr(self,'channel_drag_key',None))
        line.add_controller(src)
        dest=Gtk.DropTarget.new(str,Gdk.DragAction.MOVE)
        def drop(target,value,x,y):
            if getattr(self,'channel_drag_key',None)!=value or value==k:return False
            keys=list(self.marked) if value in self.marked else [value]
            if k in keys:return False
            self.move_channels(keys,k);return True
        dest.connect('drop',drop);line.add_controller(dest)

    def set_number(self,row):
        d,p=self.dialog('Channel number',400)
        n=Gtk.SpinButton.new_with_range(0,999999,1)
        n.set_value(self.number(row[0]) or 0)
        note=label('Zero removes the number.','muted')
        def save():
            value=n.get_value_as_int()
            if value and self.state.execute('select 1 from numbers where n=? and k!=?',(value,row[0])).fetchone():
                note.set_text('That number is already assigned.');return
            with self.state:
                self.state.execute('delete from numbers where k=?',(row[0],))
                if value:self.state.execute('insert into numbers values(?,?)',(row[0],value))
            d.close();self.update(self.page,True)
        add(p,label(row[1],'channel',True),n,note,button('Save',save,'primary'));d.present()

    def number(self,key):
        r=self.state.execute('select n from numbers where k=?',(key,)).fetchone()
        return r[0] if r else None

    def channel_logo(self,key,url,name,artwork=None):
        if artwork is None:
            row=self.state.execute('select path from artwork where k=?',(key,)).fetchone()
            saved=row[0] if row else None
        else:saved=artwork.get(key)
        size=self.prefs['logo_size']
        if saved and Path(saved).is_file():
            image=Gtk.Image.new_from_file(saved);image.set_pixel_size(size);return image
        return self.logos.image(url,name,size)

    def logo_manager(self,row=None):
        d,p=self.dialog('Channel logos',710,585)
        find=Gtk.SearchEntry(placeholder_text='Search channels',hexpand=True)
        mode=Gtk.DropDown.new_from_strings(['All','Missing','Custom'])
        status=label('','muted',True)
        results=box(True,5)
        generation=0
        def refresh(key,url,remove=False):
            if remove:
                with self.state:self.state.execute('delete from artwork where k=?',(key,))
            self.logos.forget(url);self.update(self.page,True);search()
        def pick(key):
            chooser=Gtk.FileDialog(title='Choose a local logo')
            def done(dialog,task):
                try:
                    path=dialog.open_finish(task).get_path()
                    if not path or Path(path).stat().st_size>8*1024**2:raise ValueError()
                    GdkPixbuf.Pixbuf.new_from_file_at_scale(path,72,72,True)
                except GLib.Error as exc:
                    if not exc.matches(Gio.io_error_quark(),Gio.IOErrorEnum.CANCELLED):status.set_text('Choose a readable local image.')
                    return
                except (ValueError,OSError):status.set_text('Choose a local image under 8 MiB.');return
                with self.state:self.state.execute('insert or replace into artwork values(?,?)',(key,path))
                self.update(self.page,True);search()
            chooser.open(d,None,done)
        def render(seq,rows,page):
            if seq!=generation:return
            clear(results)
            files=list(self.logos.root.glob('*.png'))
            try:mb=sum(f.stat().st_size for f in files)/1048576
            except OSError:mb=0
            status.set_text(f'{len(files):,} files ({mb:.1f} MiB)   ·   {len(self.logos.memory)} in RAM')
            if page:results.append(button('Previous',lambda:search(page=page-1)))
            for k,name,url,path in rows[:40]:
                item=add(box(False,6),self.channel_logo(k,url,name),label(name,'channel',True),
                         button('Choose…',lambda key=k:pick(key)))
                if path:item.append(button('Reset',lambda key=k,u=url:refresh(key,u,True)))
                elif url:item.append(button('Refresh',lambda key=k,u=url:refresh(key,u)))
                results.append(item)
            if len(rows)>40:results.append(button('More',lambda:search(page=page+1)))
            if not rows:results.append(label('No matching channels.','muted'))
        def search(*_,page=0):
            nonlocal generation
            generation+=1;seq=generation
            word=find.get_text().strip().casefold();view=mode.get_selected()
            failed=set(self.logos.failed)
            def work():
                rows=[]
                if (ROOT/'channels.db').exists():
                    with closing(db('channels')) as c:
                        fields,sql,order,args=selection(c,'Saved',None,word)
                        rowskip=40*page
                        overrides=dict(c.execute('select k,path from s.artwork'))
                        c.set_progress_handler(lambda:int(seq!=generation),4000)
                        try:cursor=c.execute(fields+sql+order,args)
                        except Exception:
                            if seq!=generation:return
                            raise
                        for k,name,_,_,_,_,url in cursor:
                            if seq!=generation:return
                            custom=overrides.get(k)
                            if view==2 and not custom:continue
                            if view==1 and (Path(custom).is_file() if custom else url and self.logos.key(url) not in failed):continue
                            if rowskip:rowskip-=1;continue
                            rows.append((k,name,url,custom))
                            if len(rows)>40:break
                later(render,seq,rows,page)
            background(work)
        def purge():
            nonlocal generation
            generation+=1;self.logos.clear_cache();clear(results)
            status.set_text('Cache cleared. Search again to reload logos.')
        add(p,add(box(False,8),find,mode),label('Custom logos link to local files. Reset restores provider artwork.','muted'),
            scroll(results),add(box(False,8),status,button('Clear cache',purge),button('Close',d.close)))
        if row:find.set_text(row[1])
        find.connect('search-changed',search);mode.connect('notify::selected',search)
        search();d.present()
