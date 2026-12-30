# SPDX-License-Identifier: GPL-3.0-or-later
"""Named favourite sets use stable stream IDs and per-list ordering."""
from gi.repository import Gtk
from widgets import box,add,button,label,scroll
from station import clear
from library import by_key

ICONS=['★','♥','⚽','♬','◆','●','☀','▶']
COLOURS=['#9672f9','#14956e','#e15c89','#3286dc','#d98828','#ad53ac']


class Favourites:
    def fav_sets(self):
        return self.state.execute('select name,icon,colour from favsets order by name collate nocase').fetchall()

    def fav_menu(self,row=None):
        d,p=self.dialog('Favourite lists',560,530)
        if row:p.append(label(row[1],'live',True))
        items=box(True,7)
        name=Gtk.Entry(placeholder_text='New list name',hexpand=True,max_length=60)
        icon=Gtk.DropDown.new_from_strings(ICONS)
        colour=Gtk.DropDown.new_from_strings(['Violet','Jade','Rose','Blue','Amber','Plum'])
        note=label('Use the channel menu to add more favourites.','muted',True)
        def create():
            n=name.get_text().strip()
            if not n or n.casefold() in {v[0].casefold() for v in self.fav_sets()}:
                note.set_text('Choose a unique name.');return
            with self.state:
                self.state.execute('insert into favsets values(?,?,?)',(n,icon.get_selected(),colour.get_selected()))
            name.set_text('')
            if row:toggle(n)
            else:draw()
        def toggle(n):
            k=row[0]
            with self.state:
                if not self.state.execute('delete from favitems where name=? and k=?',(n,k)).rowcount:
                    self.state.execute('insert into favitems select ?,?,coalesce(max(rank),-1)+1 from favitems where name=?',(n,k,n))
            draw();self.update(self.page,True)
        def open_set(n,guide=False):
            d.close()
            if self.full:self.fullscreen()
            if self.mini:self.picture()
            if guide and not self.guide:self.toggle_guide()
            self.choose('Stars',n)
        def remove(n):
            dlg,panel=self.dialog('Remove favourite list?',400)
            def yes():
                with self.state:
                    self.state.execute('delete from favitems where name=?',(n,))
                    self.state.execute('delete from favsets where name=?',(n,))
                if self.mode=='Stars' and self.group==n:self.choose('Favourites')
                if self.read('surf_set')==n:self.write('surf_set',None)
                dlg.close();draw()
            add(panel,label(n,'channel',True),label('Channels remain available in the playlist.','muted'),
                button('Remove list',yes),button('Cancel',dlg.close));dlg.present()
        def draw():
            clear(items)
            for n,i,c in self.fav_sets():
                line=box(False,5)
                symbol=label();symbol.set_markup(f'<span foreground="{COLOURS[c]}" size="large">{ICONS[i]}</span>')
                b=button('',lambda x=n:open_set(x),'flat');b.set_hexpand(True)
                b.set_child(label(n,'channel',True));add(line,symbol,b)
                if row:
                    present=self.state.execute('select 1 from favitems where name=? and k=?',(n,row[0])).fetchone()
                    line.append(button('Remove' if present else 'Add',lambda x=n:toggle(x)))
                else:add(line,button('TV guide',lambda x=n:open_set(x,True)),button('×',lambda x=n:remove(x),'flat','Delete list'))
                items.append(line)
        add(p,add(box(False,5),name,icon,colour,button('Create',create,'primary')),note,scroll(items),
            label('Drag channels to arrange each list. The last opened list is used for favourite surfing.','muted',True))
        surf=Gtk.Switch(active=self.prefs['only_favourites'])
        def change(*_):
            self.prefs['only_favourites']=surf.get_active();self.write('options',self.prefs)
        surf.connect('notify::active',change)
        add(p,add(box(False,8),label('Channel up/down stays in favourites','',True),surf),button('Close',d.close))
        draw();d.present()

    def surf(self,delta):
        n=self.read('surf_set')
        if n:
            keys=[k for k, in self.state.execute('select k from favitems where name=? order by rank',(n,))]
        else:keys=[k for k, in self.state.execute('select k from fav order by rowid')]
        current=self.target_key if self.resolving else self.playing[0]
        index=keys.index(current) if current in keys else (-1 if delta>0 else 0)
        for i in range(1,len(keys)+1):
            row=by_key(keys[(index+i*delta)%len(keys)])
            if row:self.play(row);return
        self.flash('No available favourites')

    def order_favs(self,keys,before):
        from channels import rearrange
        n=self.group
        order=[k for k, in self.state.execute('select k from favitems where name=? order by rank',(n,))]
        with self.state:self.state.executemany('update favitems set rank=? where name=? and k=?',
            ((i,n,k) for i,k in enumerate(rearrange(order,keys,before))))
        if self.mark_mode:self.select_toggle()
        self.update(self.page,True)
