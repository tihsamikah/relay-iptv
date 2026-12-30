# SPDX-License-Identifier: GPL-3.0-or-later
"""Collect playlist, guide and Xtream inputs for the background import workflow."""
from widgets import *
from library import *

class Sources:
    def sources_dialog(self,welcome=False):
        d=Gtk.Window(application=self,title='Library sources',transient_for=self.get_active_window() or self.win,modal=True,default_width=580)
        panel=box(True,12,24);d.set_child(panel)
        stack=Gtk.Stack()
        tabs=Gtk.StackSwitcher(stack=stack,halign=Gtk.Align.START)
        files=box(True,10);xc=box(True,9)
        stack.add_titled(files,'files','M3U & XMLTV')
        stack.add_titled(xc,'xc','Xtream Codes')
        add(panel,label('Welcome to Relay IPTV' if welcome else 'Library sources','title'))
        source=add(box(True,12),tabs,stack)
        files.append(label('Select an M3U playlist and an optional guide.' if welcome else 'Add either source or both. Existing providers stay available.','muted'))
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
            legacy=DEFAULT/('channels.m3u' if kind=='channels' else 'guide.xml')
            if welcome and legacy.is_file():e.set_text(str(legacy))
            fields[kind]=e
            add(files,label(title,'channel'),label(desc,'muted',True),add(box(False,8),e,button('Browse…',lambda field=e:browse(field))))
        def save():
            if stack.get_visible_child_name()=='xc':
                try:login=xtream.account(server.get_text(),user.get_text(),password.get_text())
                except ValueError:
                    if welcome:wizard.go(0)
                    error.set_text('Enter the HTTP(S) server URL, username and password.')
                    return
                ref=xtream.reference(login)
                jobs=[('channels',ref)]
                if guide.get_active():jobs.append(('guide',ref))
                if welcome:return wizard.submit(jobs,login,error)
                d.close();self.load(jobs,login);return
            jobs=[(k,os.path.expanduser(e.get_text().strip())) for k,e in fields.items() if e.get_text().strip()]
            if welcome:return wizard.submit(jobs,None,error)
            d.close();self.load(jobs)
        if welcome:
            from welcome import Welcome
            d.set_title('Welcome to Relay IPTV');d.set_default_size(610,615)
            wizard=Welcome(self,d,source,save)
            add(panel,wizard.pages,error,wizard.nav);d.present();return
        add(panel,source,label('New sources are added. Import the same source again to refresh it.','muted'),
            error,
            add(box(False,8),label('','',True),button('Cancel',d.close),button('Import',save,'primary')))
        d.present()
