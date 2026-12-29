"""Local playlist edits and portable data controls."""
from gi.repository import Gdk, Gio, Gtk
from widgets import add, box, button, label, scroll, later, background
from library import db, group_hidden
import contextlib
import portable


class Organiser:
    def reload_edits(self):
        self.read_groups()
        self.library(True)
        if self.playing:
            from library import by_key
            self.playing=by_key(self.playing[0]) or self.playing
            self.track.set_text(self.playing[1])

    def named(self,kind,n):
        return self.labels.get(n,n) if kind=='Group' else n

    def ordered(self,kind,items):
        return sorted(items,key=lambda n:self.ranks.get((kind,n),10**9))

    def drag_group(self,widget,kind,n,redraw):
        src=Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        def prepare(*_):
            self.dragging=(kind,n)
            return Gdk.ContentProvider.new_for_value(n)
        src.connect('prepare',prepare)
        src.connect('drag-end',lambda *_:setattr(self,'dragging',None))
        widget.add_controller(src)
        dest=Gtk.DropTarget.new(str,Gdk.DragAction.MOVE)
        def drop(target,value,x,y):
            if getattr(self,'dragging',None)!=(kind,value) or n==value:return False
            names=self.ordered(kind,self.names if kind=='Custom' else [g for g,_ in self.groups])
            if n not in names or value not in names:return False
            index=names.index(n)
            names.remove(value);names.insert(index,value)
            with self.state:
                self.state.executemany('insert or replace into ordering values(?,?,?)',
                    [(kind,item,i) for i,item in enumerate(names)])
            self.read_groups()
            later(redraw)
            return True
        dest.connect('drop',drop)
        widget.add_controller(dest)

    def rename_item(self,kind,key,original,done):
        d,panel=self.dialog('Rename '+kind.lower())
        current=self.labels.get(key,'') if kind=='Group' else key
        if kind=='Channel':
            r=self.state.execute('select title from aliases where k=?',(key,)).fetchone()
            current=r[0] if r else ''
        field=Gtk.Entry(text=current or original,max_length=200)
        hint=label('Blank restores the provider name.' if kind!='Custom group' else 'Choose a unique name.','muted')
        def save():
            title=field.get_text().strip()
            with self.state:
                if kind=='Custom group':
                    if not title or (title!=key and title in self.names):
                        hint.set_text('Enter a unique name.');return
                    self.state.execute('update collections set name=? where name=?',(title,key))
                    self.state.execute('update members set name=? where name=?',(title,key))
                    self.state.execute("update ordering set item=? where kind='Custom' and item=?",(title,key))
                    if self.mode=='Custom' and self.group==key:self.group=title
                else:
                    table,col=('labels','g') if kind=='Group' else ('aliases','k')
                    self.state.execute(f'delete from {table} where {col}=?',(key,))
                    if title and title!=original:self.state.execute(f'insert into {table} values(?,?)',(key,title))
            d.close();self.reload_edits();done()
        field.connect('activate',lambda *_:save())
        add(panel,field,hint,add(box(False,8),label('','',True),button('Cancel',d.close),button('Save',save,'primary')))
        d.present();field.select_region(0,-1)

    def edit_channel(self,row):
        d,panel=self.dialog('Channel options')
        key=row[0]
        with contextlib.closing(db('channels')) as c:
            r=c.execute('select name from ch where k=? limit 1',(key,)).fetchone()
        if not r:d.close();return
        hidden=self.state.execute('select 1 from excluded where k=?',(key,)).fetchone()
        def hide():
            with self.state:
                self.state.execute('delete from excluded where k=?' if hidden else
                                   'insert or ignore into excluded values(?)',(key,))
            d.close();self.update(self.page,True)
        def rename():
            d.close();self.rename_item('Channel',key,r[0],lambda:None)
        add(panel,label(row[1],'live',True),button('Rename channel',rename),
            button('Show channel' if hidden else 'Hide channel',hide),
            label('Hidden channels stay in saved lists and history.','muted'),button('Close',d.close))
        d.present()

    def tools_dialog(self):
        d,panel=self.dialog('Playlist tools',590,550)
        pages=Gtk.Stack(vexpand=True)
        switch=Gtk.StackSwitcher(stack=pages,halign=Gtk.Align.START)
        add(panel,switch,pages)
        groups=box(True,8);rules=box(True,8);files=box(True,10)
        pages.add_titled(groups,'groups','Groups')
        pages.add_titled(rules,'rules','Hide rules')
        pages.add_titled(files,'files','Export & backup')
        def jump(mode):
            d.close();self.choose(mode)
        def manage():
            d.close();self.manage()
        search=Gtk.SearchEntry(placeholder_text='Find a group to rename or move')
        group_list=box(True,3)
        add(groups,label('Drag groups to reorder within each section. Changes save immediately.','muted'),
            add(box(False,6),button('Bulk visibility',manage),button('Duplicates',lambda:jump('Duplicates')),
                button('Hidden channels',lambda:jump('Hidden'))),search,scroll(group_list))
        def draw(start=0):
            while w:=group_list.get_first_child():group_list.remove(w)
            term=search.get_text().casefold()
            rows=[(k,n) for k,items in [('Custom',self.names),('Group',[g for g,_ in self.groups])]
                  for n in self.ordered(k,items) if term in (self.named(k,n)+' '+n).casefold()]
            if start:group_list.append(button('Previous groups',lambda:draw(start-100)))
            for k,n in rows[start:start+100]:
                def rename(kind=k,key=n):
                    self.rename_item('Custom group' if kind=='Custom' else 'Group',key,key,lambda:draw(start))
                title=label(self.named(k,n),'',True);title.set_tooltip_text(n)
                line=add(box(False,10),label('⠿','muted'),title,label('Custom' if k=='Custom' else 'Provider','muted'),
                         button('Rename',rename,'flat'))
                self.drag_group(line,k,n,lambda:(self.draw_groups(),draw(start)))
                group_list.append(line)
            if start+100<len(rows):group_list.append(button('More groups',lambda:draw(start+100)))
        search.connect('search-changed',lambda *_:draw());draw()
        scopes=['Group','Channel','Country','Language']
        scope=Gtk.DropDown.new_from_strings(scopes)
        word=Gtk.Entry(placeholder_text='Keyword or tag',hexpand=True,max_length=80)
        listing=box(True,5)
        def show_rules():
            while w:=listing.get_first_child():listing.remove(w)
            for kind,t in self.rules:
                def remove(k=kind,text=t):
                    with self.state:self.state.execute('delete from rules where scope=? and term=?',(k,text))
                    self.reload_edits();show_rules()
                listing.append(add(box(False,10),label(kind,'live'),label(t,'',True),button('Remove',remove)))
            if not self.rules:listing.append(label('No automatic hide rules.','muted'))
        def create():
            t=word.get_text().strip()
            if not t:return
            with self.state:
                self.state.execute('insert or ignore into rules values(?,?)',(scopes[scope.get_selected()],t))
            word.set_text('');self.reload_edits();show_rules()
        word.connect('activate',lambda *_:create())
        add(rules,label('Group and channel rules match part of the original name.','muted'),
            label('Country and language match whole group tags or playlist metadata.','muted'),
            label('Use the exact tag your provider uses, such as UK or English.','muted'),
            add(box(False,6),scope,word,button('Hide matches',create,'primary')),scroll(listing))
        show_rules()
        status=label('','live',True)
        status.set_wrap(True);status.set_ellipsize(0)
        def result(text):
            files.set_sensitive(True);status.set_text(text)
        def recover(data):
            from preferences import defaults
            self.snapshot()
            portable.restore(self.state,data)
            self.prefs.clear();self.prefs.update(defaults|data['options'])
            self.volume.set_value(self.prefs['volume']);self.update_speaker()
            self.top.set_position(self.prefs['sidebar_width'])
            self.filter.set_text('');self.gstart=0
            self.player.set('mute','yes' if self.prefs['muted'] else 'no')
            self.player.set('hwdec','auto-safe' if self.prefs['hardware'] else 'no')
            self.read_groups();self.choose('All channels');self.paint_meter()
            d.close();self.notice.set_text('Preferences restored. Previous settings saved in backups.')
        def choose(action):
            if self.busy:
                result('Wait for the current library update to finish.');return
            dialog=Gtk.FileDialog()
            playlist=action=='playlist'
            restoring=action=='restore'
            selection=(self.mode,self.group,self.search.get_text())
            if not restoring:dialog.set_initial_name('Relay.m3u' if playlist else 'Relay.relay')
            def complete(obj,res):
                try:
                    f=obj.open_finish(res) if restoring else obj.save_finish(res)
                    path=f.get_path()
                    if not path:raise ValueError()
                    if restoring:
                        data=portable.read_backup(path)
                        def confirm():
                            try:recover(data)
                            except Exception:result('Restore failed. Check the backup file.')
                            confirm_dialog.close()
                        confirm_dialog,b=self.dialog('Replace preferences?')
                        add(b,label('This replaces favourites, groups, rules and settings.','channel'),
                            label('Relay will save your current settings before restoring.','muted'),
                            button('Cancel',confirm_dialog.close),button('Restore',confirm,'primary'))
                        confirm_dialog.present()
                    elif playlist:
                        files.set_sensitive(False);status.set_text('Exporting…')
                        def run():
                            try:msg=f'Exported {portable.export(path,*selection):,} channels.'
                            except Exception:msg='Export failed. Check the selection, file and keyring.'
                            later(result,msg)
                        background(run)
                    else:
                        self.snapshot();portable.backup(self.state,path);result('Backup saved.')
                except GLib.Error:pass
                except Exception:result('Check the selected file and permissions.')
            if restoring:dialog.open(d,None,complete)
            else:dialog.save(d,None,complete)
        def folder():
            directory=portable.library.ROOT/'backups'
            directory.mkdir(mode=0o700,exist_ok=True)
            Gio.AppInfo.launch_default_for_uri(directory.as_uri(),None)
        restore_btn=button('Restore backup',lambda:choose('restore'))
        restore_btn.set_sensitive(not self.playing and not self.busy)
        add(files,label('PORTABLE SETTINGS','cap'),
            label('Includes preferences, favourites, groups, aliases and hide rules.','muted'),
            label('Excludes provider logins, stream URLs, guide data and history.','muted'),
            add(box(False,8),button('Save backup',lambda:choose('save'),'primary'),restore_btn,button('Open backups',folder)),
            label('Stop playback and finish updates before restoring.','muted'),
            label('PLAYABLE M3U','cap'),label('All matching pages   ·   '+self.heading.get_text(),'channel',True),
            label('Contains private stream links that may include your password.','muted'),
            label('Only transfer this file to devices you trust.','muted'),
            button('Export current results as M3U',lambda:choose('playlist')),status)
        panel.append(button('Done',d.close));d.present()
