from widgets import *
from library import *

class Sources:
    def sources_dialog(self):
        d=Gtk.Window(application=self,title='Library sources',transient_for=self.get_active_window() or self.win,modal=True,default_width=580)
        panel=box(True,12,24);d.set_child(panel)
        stack=Gtk.Stack()
        tabs=Gtk.StackSwitcher(stack=stack,halign=Gtk.Align.START)
        files=box(True,10);xc=box(True,9)
        stack.add_titled(files,'files','M3U & XMLTV')
        stack.add_titled(xc,'xc','Xtream Codes')
        add(panel,label('Library sources','title'),tabs,stack)
        files.append(label('Add either source or both. Existing providers stay available.','muted'))
        server=Gtk.Entry(placeholder_text='https://provider.example:8080')
        user=Gtk.Entry(placeholder_text='Provider username')
        password=Gtk.PasswordEntry(show_peek_icon=True)
        guide=Gtk.CheckButton(label='Also import the provider’s XMLTV guide')
        existing=info('channels')
        saved=bool(existing and existing[0].startswith('xc:'))
        if saved:
            stack.set_visible_child_name('xc')
            guide.set_active(bool(info('guide') and info('guide')[0]==existing[0]))
        add(xc,label('Use Refresh for the saved account, or enter a new login below.' if saved else 'Import live TV channels and groups from your provider.','muted'),
            label('Server URL','channel'),server,label('Username','channel'),user,
            label('Password','channel'),password,guide,
            label('Relay uses your desktop keyring. HTTP sends credentials unencrypted.','muted'))
        error=label('','live',True)
        fields={}
        def browse(e):
            dialog=Gtk.FileDialog()
            def ready(obj,res):
                try:e.set_text(obj.open_finish(res).get_path() or '')
                except GLib.Error:pass
            dialog.open(d,None,ready)
        for kind,title in [('channels','M3U playlist'),('guide','XMLTV guide (optional)')]:
            old=info(kind)
            desc='No source selected'
            if old:desc=('Xtream Codes' if old[0].startswith('xc:') else 'Saved URL' if old[0].startswith('http') else Path(old[0]).name)+f'  ·  {old[1]:,} entries'
            e=Gtk.Entry(hexpand=True,placeholder_text='File path or URL',visibility=False)
            fields[kind]=e
            add(files,label(title,'channel'),label(desc,'muted',True),add(box(False,8),e,button('Browse…',lambda field=e:browse(field))))
        def save():
            if stack.get_visible_child_name()=='xc':
                try:login=xtream.account(server.get_text(),user.get_text(),password.get_text())
                except ValueError:
                    error.set_text('Enter the HTTP(S) server URL, username and password.')
                    return
                ref=xtream.reference(login)
                jobs=[('channels',ref)]
                if guide.get_active():jobs.append(('guide',ref))
                d.close();self.load(jobs,login);return
            jobs=[(k,os.path.expanduser(e.get_text().strip())) for k,e in fields.items() if e.get_text().strip()]
            d.close();self.load(jobs)
        add(panel,label('New sources are added. Import the same source again to refresh it.','muted'),
            error,
            add(box(False,8),label('','',True),button('Cancel',d.close),button('Import',save,'primary')))
        d.present()
