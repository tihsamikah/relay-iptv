# SPDX-License-Identifier: GPL-3.0-or-later
"""Local playlist edits and portable data controls."""
from gi.repository import Gdk, Gio, Gtk, GLib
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

    def change_name(self,kind,key,title):
        if kind=='Custom':
            if not title or (title!=key and title in self.names):
                return False
            with self.state:
                self.state.execute('update collections set name=? where name=?',(title,key))
                self.state.execute('update members set name=? where name=?',(title,key))
                self.state.execute("update ordering set item=? where kind='Custom' and item=?",(title,key))
            if self.mode=='Custom' and self.group==key:self.group=title
        else:
            original=key
            if kind=='Channel':
                with contextlib.closing(db('channels')) as c:
                    r=c.execute('select name from ch where k=? limit 1',(key,)).fetchone()
                if not r:return False
                original=r[0]
            table,col=('labels','g') if kind=='Group' else ('aliases','k')
            with self.state:
                self.state.execute(f'delete from {table} where {col}=?',(key,))
                if title and title!=original:self.state.execute(f'insert into {table} values(?,?)',(key,title))
        self.reload_edits()
        return True

    def init_undo(self):
        self.undo_timer=None
        self.undo_actions=[]
        self.undo_label=label('','live',True)
        self.undo_label.set_hexpand(False);self.undo_label.set_max_width_chars(42)
        self.undo_label.set_width_chars(-1)
        self.undo_button=button('Undo',self.undo_hide,'flat')
        self.undo_bar=add(box(False,3),self.undo_button,self.undo_label,label('','',True))
        self.undo_bar.set_visible(False)
        return self.undo_bar

    def update_undo(self):
        if self.undo_timer:
            GLib.source_remove(self.undo_timer)
            self.undo_timer=None
        active=bool(self.undo_actions)
        self.undo_bar.set_visible(active)
        self.position.set_visible(not active)
        if active:
            message=self.undo_actions[-1][0]
            self.undo_label.set_text(message)
            self.undo_label.set_tooltip_text(message)
            def expire():
                self.undo_timer=None
                self.undo_actions.clear()
                self.update_undo()
                return False
            self.undo_timer=GLib.timeout_add_seconds(10,expire)

    def undo_hide(self):
        if self.undo_actions:
            _,restore=self.undo_actions.pop()
            restore()
            self.update_undo()

    def hide_item(self,kind,key,title,confirmed=False):
        if self.prefs['confirm_hide'] and not confirmed:
            table,col=('hidden','g') if kind=='Group' else ('excluded','k')
            if not self.state.execute(f'select 1 from {table} where {col}=?',(key,)).fetchone():
                d,p=self.dialog('Hide this item?')
                add(p,label(title,'',True),add(box(False,6),button('Cancel',d.close),button('Hide',lambda:(d.close(),self.hide_item(kind,key,title,True)),'primary')))
                d.present();return
        group=kind=='Group'
        table,col=('hidden','g') if group else ('excluded','k')
        hidden=self.state.execute(f'select 1 from {table} where {col}=?',(key,)).fetchone()
        def apply(hide):
            with self.state:
                if hide:self.state.execute(f'insert or ignore into {table} values(?)',(key,))
                else:self.state.execute(f'delete from {table} where {col}=?',(key,))
            self.count_visibility()
            if group:self.reload_edits()
            else:self.update(self.page,True)
        apply(not hidden)
        self.undo_actions.append((('Shown  ·  ' if hidden else 'Hidden  ·  ')+title,
                                  lambda:apply(bool(hidden))))
        self.update_undo()

    def quick_row(self,normal,kind,key,title,done=None):
        """One editable row. Keep the underlying list and scroll position intact."""
        outer=Gtk.Stack(hexpand=True,hhomogeneous=False,vhomogeneous=False)
        outer.add_named(normal,'row')
        actions=box(False,0)
        normal.append(actions)
        normal.add_css_class('editable-row')
        def icon(name,tip,callback):
            b=button('',callback,'flat',tip)
            b.set_icon_name(name+'-symbolic')
            b.add_css_class('quick')
            b.update_property([Gtk.AccessibleProperty.LABEL],[tip])
            return b
        def begin():
            if outer.get_visible_child_name()!='row':return
            entry=Gtk.Entry(text=title,hexpand=True,width_chars=3,max_width_chars=5)
            entry.add_css_class('quick-name')
            if kind!='Custom':
                entry.set_placeholder_text('Original name')
                entry.set_tooltip_text('Clear to restore the provider name')
            editor=box(False,2)
            def cancel():
                if editor.get_parent() is outer:
                    outer.set_visible_child_name('row')
                    outer.remove(editor)
                    pencil.grab_focus()
            def save():
                if editor.get_parent() is not outer:return
                if not self.change_name(kind,key,entry.get_text().strip()):
                    entry.add_css_class('invalid')
                    entry.set_tooltip_text('Choose a unique, non-empty name')
                    entry.grab_focus()
                    return
                if done:done()
            def escape(_ctl,code,*_):
                if code!=Gdk.KEY_Escape:return False
                cancel();return True
            keys=Gtk.EventControllerKey()
            keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            keys.connect('key-pressed',escape)
            editor.add_controller(keys)
            entry.connect('activate',lambda *_:save())
            entry.connect('changed',lambda *_:entry.remove_css_class('invalid'))
            add(editor,entry,icon('object-select','Save name',save),icon('window-close','Cancel rename',cancel))
            outer.add_named(editor,'editor')
            outer.set_visible_child_name('editor')
            entry.grab_focus();entry.select_region(0,-1)
        noun='channel' if kind=='Channel' else 'group'
        pencil=icon('document-edit','Rename '+noun,begin)
        actions.append(pencil)
        if kind!='Custom' and not done:
            hidden=kind=='Channel' and self.state.execute('select 1 from excluded where k=?',(key,)).fetchone()
            eye=icon('view-reveal' if hidden else 'view-conceal',
                     ('Show ' if hidden else 'Hide ')+noun,lambda:self.hide_item(kind,key,title))
            if hidden:eye.add_css_class('revealed')
            actions.append(eye)
        return outer

    def tools_dialog(self):
        d,panel=self.dialog('Playlist tools',590,550)
        pages=Gtk.Stack(vexpand=True)
        switch=Gtk.StackSwitcher(stack=pages,halign=Gtk.Align.START)
        add(panel,switch,button('Open playlist editor',lambda:(d.close(),self.playlist_editor()),'primary'),pages)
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
            add(box(False,6),button('Bulk visibility',manage),button('Versions',self.versions),
                button('Hidden channels',lambda:jump('Hidden'))),search,scroll(group_list))
        def draw(start=0):
            while w:=group_list.get_first_child():group_list.remove(w)
            term=search.get_text().casefold()
            rows=[(k,n) for k,items in [('Custom',self.names),('Group',[g for g,_ in self.groups])]
                  for n in self.ordered(k,items) if term in (self.named(k,n)+' '+n).casefold()]
            if start:group_list.append(button('Previous groups',lambda:draw(start-100)))
            for k,n in rows[start:start+100]:
                title=label(self.named(k,n),'',True);title.set_tooltip_text(n)
                line=add(box(False,10),label('⠿','muted'),title,label('Custom' if k=='Custom' else 'Provider','muted'))
                self.drag_group(line,k,n,lambda:(self.draw_groups(),draw(start)))
                group_list.append(self.quick_row(line,k,n,self.named(k,n),lambda:draw(start)))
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
            from tuning import migrate
            self.snapshot()
            if self.playing or self.busy or self.pending_job:raise ValueError()
            portable.restore(self.state,data)
            import catalog
            from controls import restore_bindings
            self.feeds=catalog.read(self.state);self.scope=None;self.sync_feeds();self.scan_coverage()
            self.jobs=self.read('record_schedule',[])
            self.starred=set(self.read('starred',[]))
            self.bindings=restore_bindings(self.read('bindings',{}))
            self.key_hints()
            self.group_section.set_expanded(self.read('groups_open',True))
            self.provider_section.set_expanded(self.read('providers_open',False))
            self.undo_actions.clear();self.update_undo()
            self.prefs.clear();self.prefs.update(defaults|migrate(data['options']))
            self.volume.set_value(self.prefs['volume']);self.update_speaker()
            self.top.set_position(self.prefs['sidebar_width'])
            self.filter.set_text('');self.gstart=0
            self.player.set('mute','yes' if self.prefs['muted'] else 'no')
            self.player.profile={};self.player.configure()
            self.nav_settings();self.toolbar()
            self.read_groups();self.choose('All channels');self.paint_meter();self.appearance();self.count_visibility()
            self.intervals.set_selected((30,60,120).index(self.prefs['interval']))
            d.close()
            self.rebuild(kinds=['channels','guide'])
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
                        extras=data.get('extras',{})
                        prefs=extras.get('prefs',{})
                        sources=extras.get('feeds',[])
                        known={(f['kind'],f['ref']) for f in self.feeds}
                        count=sum((f['kind'],f['ref']) in known for f in sources)
                        add(b,label('This replaces favourites, groups, rules and settings.','channel'),
                            label(f"{count} of {len(sources)} sources matched   ·   {len(data['tables']['fav'])} favourites"),
                            label(f"{len(prefs.get('record_schedule',[]))} schedules   ·   {len(prefs.get('series',[]))} series   ·   {len(extras.get('logos',{}))} logos"),
                            label('Schedules can switch playback. Automatic deletion stays off.' if extras else 'Legacy file without a checksum.','muted'),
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
            button('Automatic backups and logo options',self.backup_settings),
            label('Stop playback and finish updates before restoring.','muted'),
            label('PLAYABLE M3U','cap'),label('All matching pages   ·   '+self.heading.get_text(),'channel',True),
            label('Contains private stream links that may include your password.','muted'),
            label('Only transfer this file to devices you trust.','muted'),
            button('Export current results as M3U',lambda:choose('playlist')),status)
        panel.append(button('Done',d.close));d.present()
