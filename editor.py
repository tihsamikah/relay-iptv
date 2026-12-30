# SPDX-License-Identifier: GPL-3.0-or-later
"""Paged GTK editor for the combined library."""
from contextlib import closing
import json
from gi.repository import Gtk,GLib
from widgets import add,box,button,label,scroll,style,background,later
from station import clear,multiline
import library
import playlist as pl

PAGE=60


def choice(options):
    return Gtk.DropDown.new_from_strings(options)


def cell(text,css=''):
    w=label(text,css,True)
    w.set_tooltip_text(text)
    return w


def columns(*widgets,wide=False):
    grid=Gtk.Grid(column_homogeneous=True,column_spacing=10,hexpand=True)
    pos=0
    for w in widgets:
        width=2 if wide and not pos else 1
        grid.attach(w,pos,0,width,1)
        pos+=width
    return grid


class Editor:
    def playlist_editor(self):
        if self.busy or not self.loaded:
            self.notice.set_text('Finish importing a playlist before opening the editor.');return
        if getattr(self,'editing_playlist',False):return
        self.editing_playlist=True
        PlaylistWindow(self)


class PlaylistWindow:
    def __init__(self,app):
        self.app=app
        self.window,d=app.dialog('Playlist editor',1180,750)
        self.window.connect('close-request',self.closed)
        self.window.set_resizable(True)
        self.window.set_size_request(810,540)
        self.loading=False
        self.plan=None
        self.rows=[];self.selected=set();self.group_keys=['']
        self.channels={};self.groups={}
        self.mode=choice(['Channels','Groups','Saved rules'])
        self.find=Gtk.SearchEntry(placeholder_text='Search original or display names',hexpand=True)
        self.sources=['',*app.enabled]
        self.source=choice(['All providers',*[f['name'] for f in app.enabled.values()]])
        self.group=choice(['All groups']);self.group.set_enable_search(True)
        self.visibility=choice(['All items','Hidden here','Shown here','Edited'])
        self.undo=button('↶  Undo',lambda:self.history(True))
        self.redo=button('↷  Redo',lambda:self.history(False))
        self.filters=add(box(False,8),self.find,self.source,self.group,self.visibility)
        header=add(box(False,10),self.mode,label('','',True),self.undo,self.redo,button('Close',self.window.close))
        self.page_select=button('Select page',self.select_page)
        self.all_select=button('Select all results',self.select_all)
        self.selection=cell('','live')
        self.pick=add(box(False,7),self.page_select,self.all_select,button('Clear',self.clear_selection),self.selection)
        self.headings=box(False,10,6)
        self.table=box(True,0)
        self.scroller=scroll(self.table)
        self.previous=button('‹',lambda:self.draw(self.page-1),tip='Previous page')
        self.next=button('›',lambda:self.draw(self.page+1),tip='Next page')
        self.position=cell('','muted')
        navigation=add(box(False,8),self.position,self.previous,self.next)
        left=add(box(True,8),self.pick,self.headings,self.scroller,navigation)
        left.set_hexpand(True)
        self.action=choice(pl.ACTIONS)
        self.find_text=Gtk.Entry(placeholder_text='Find text',max_length=512)
        self.value=Gtk.Entry(max_length=512)
        self.destination=choice(['New group…'])
        self.destination.set_enable_search(True)
        self.destination.connect('notify::selected',self.adjust)
        self.regex=Gtk.CheckButton(label='Regular expression')
        self.options={k:Gtk.CheckButton(label=t,active=k!='case') for k,t in [
            ('prefix','Remove provider prefix'),('quality','Remove quality suffixes'),
            ('codec','Remove codec suffixes'),('case','Title case and common initials')]}
        self.keep=Gtk.CheckButton(label='Save for future imports')
        self.scope=multiline('')
        self.help=multiline('')
        self.form=add(box(True,10),label('BULK EDIT','cap'),self.action,*self.options.values(),
                      self.find_text,self.destination,self.value,self.regex,self.help,Gtk.Separator(),self.keep,self.scope)
        self.preview_btn=button('Preview changes',self.preview,'primary')
        self.apply_btn=button('Apply changes',self.apply,'primary')
        self.back=button('Back to editing',self.cancel)
        self.summary=multiline('')
        self.summary.set_max_width_chars(29)
        self.summary_scroll=scroll(self.summary)
        self.errors_only=Gtk.CheckButton(label='Show errors only')
        self.errors_only.connect('toggled',lambda *_:self.draw(0) if self.plan else None)
        self.side=style(box(True,12,4),'editor-side')
        self.side.set_size_request(295,-1)
        self.form_scroll=scroll(self.form)
        add(self.side,self.form_scroll,self.preview_btn,self.summary_scroll,self.errors_only,self.back,self.apply_btn)
        self.note=cell('','muted')
        self.body=add(box(False,18),left,self.side)
        add(d,header,self.filters,self.body,self.note)
        self.mode.connect('notify::selected',self.switch)
        self.find.connect('search-changed',self.filter)
        for w in (self.source,self.group,self.visibility):w.connect('notify::selected',self.filter)
        self.action.connect('notify::selected',self.change_action)
        self.keep.connect('toggled',self.adjust)
        self.regex.connect('toggled',self.adjust)
        self.window.present()
        self.reload()

    def closed(self,*_):
        if self.loading:return True
        self.app.editing_playlist=False
        self.app.schedule()
        return False

    def run(self,work,then,text):
        if self.loading:return
        self.loading=True
        self.note.set_text(text)
        self.window.get_child().set_sensitive(False)
        def finish(result,error):
            self.loading=False
            self.window.get_child().set_sensitive(True)
            if error:self.note.set_text(error)
            else:then(result)
        def task():
            try:result=work()
            except ValueError as err:later(finish,None,str(err))
            except Exception:later(finish,None,'Could not complete this edit. Check storage and retry.')
            else:later(finish,result,None)
        background(task)

    def reload(self,message=''):
        def loaded(result):
            self.channels,self.groups=result
            self.keep.set_active(False)
            self.loading=True
            old=self.group_keys[self.group.get_selected()]
            self.group_keys=['',*self.groups]
            titles=[g.name+'  ('+g.key+')' if g.alias else g.name for g in self.groups.values()]
            self.group.set_model(Gtk.StringList.new(['All groups',*titles]))
            self.destination.set_model(Gtk.StringList.new(['New group…',*titles]))
            self.destination.set_selected(0)
            self.group.set_selected(self.group_keys.index(old) if old in self.group_keys else 0)
            self.loading=False
            self.plan=None;self.switch()
            self.note.set_text(message or 'Edits stay local. Hidden here refers to direct hides. Group visibility and hide rules also apply.')
        self.run(pl.load,loaded,'Reading the local library…')

    def switch(self,*_):
        if self.loading:return
        mode=self.mode.get_selected()
        self.filters.set_visible(mode!=2)
        self.source.set_visible(mode==0);self.group.set_visible(mode==0)
        self.keep.set_active(False)
        self.filter()
        self.layout()

    def layout(self):
        preview=self.plan is not None
        rules=self.mode.get_selected()==2
        self.mode.set_sensitive(not preview);self.filters.set_sensitive(not preview)
        self.pick.set_visible(not preview and not rules)
        self.side.set_visible(preview or not rules)
        self.form_scroll.set_visible(not preview);self.preview_btn.set_visible(not preview)
        self.errors_only.set_visible(bool(preview and self.plan.errors))
        for w in (self.summary_scroll,self.back,self.apply_btn):w.set_visible(preview)
        self.summary.set_vexpand(True);self.summary.set_valign(Gtk.Align.START)
        for w,done in ((self.undo,1),(self.redo,0)):
            order='desc' if done else 'asc'
            row=self.app.state.execute('select description from edit_history where done=? order by seq '+order+' limit 1',(done,)).fetchone()
            w.set_sensitive(bool(row) and not preview)
            w.set_tooltip_text(row[0] if row else '')
        self.adjust()

    def current_scope(self):
        if self.mode.get_selected():return '','',self.find.get_text().strip()
        return self.sources[self.source.get_selected()],self.group_keys[self.group.get_selected()],self.find.get_text().strip()

    def filter(self,*_):
        if self.loading or self.plan:return
        self.selected.clear()
        mode=self.mode.get_selected()
        if mode==2:
            self.rows=[(k,json.loads(v)) for k,v in self.app.state.execute('select * from edit_rules order by id')]
        else:
            provider,group,term=self.current_scope()
            state=self.visibility.get_selected()
            self.rows=[r for r in (self.groups if mode else self.channels).values()
                       if (not state or (state==1 and r.hidden) or (state==2 and not r.hidden)
                           or (state==3 and (r.hidden or r.alias or r.destination)))
                       and pl.matches(r,provider,group,term)]
        self.adjust();self.draw(0)

    def scope_text(self,rule):
        provider=self.app.playlists.get(rule['provider'],{}).get('name','Unavailable provider') if rule['provider'] else 'All providers'
        return '   /   '.join(filter(None,[provider,rule['group'] or 'All groups',rule['term']]))

    def change_action(self,*_):
        self.keep.set_active(False)
        self.value.set_text('')
        self.destination.set_selected(0)
        self.adjust()

    def adjust(self,*_):
        if self.loading:return
        code=pl.CODES[self.action.get_selected()]
        for w in self.options.values():w.set_visible(code=='clean')
        self.find_text.set_visible(code=='replace');self.regex.set_visible(code=='replace')
        self.destination.set_visible(code=='move')
        self.value.set_visible(code in ('rename','replace') or (code=='move' and self.destination.get_selected()==0))
        self.value.set_placeholder_text({'rename':'New display name','move':'New group name'}.get(code,'Replacement (leave blank to remove)'))
        tips={'clean':'For example, UK | BBC ONE FHD HEVC can become BBC One.',
              'replace':r'Use \1 to insert the first captured group.' if self.regex.get_active() else 'Matches exact text, including case.',
              'rename':'Assign the same display name to each selected item.',
              'hide':'Hide from normal browsing. Saved lists are retained.',
              'show':'Remove direct hides. Other filters may still hide an item.',
              'move':'Move channels into a local group. Selecting groups moves their current channels across all providers.',
              'reset':'Clear local names to show original names.',
              'return':'Clear local moves and restore source group membership.'}
        self.help.set_text(tips[code])
        can_save=self.mode.get_selected()==0 and code in ('clean','replace','move','hide')
        self.keep.set_visible(can_save)
        self.scope.set_visible(can_save and self.keep.get_active())
        if self.scope.get_visible():
            provider,group,term=self.current_scope()
            self.scope.set_text('Future scope\n'+self.scope_text(pl.spec(code,provider=provider,group=group,term=term))+
                                '\nApplies to every new channel matching these filters. Selection and visibility are for this edit only.')

    def select_page(self):
        self.selected.update(r.key for r in self.rows[self.page*PAGE:(self.page+1)*PAGE])
        self.draw(self.page)

    def select_all(self):
        self.selected={r.key for r in self.rows}
        self.draw(self.page)

    def clear_selection(self):
        self.selected.clear();self.draw(self.page)

    def count(self):
        self.selection.set_text(f'{len(self.selected):,} selected')
        self.preview_btn.set_sensitive(bool(self.selected))

    def draw(self,page):
        clear(self.table);clear(self.headings)
        rows=self.rows
        if self.plan:rows=self.plan.errors if self.errors_only.get_active() else self.plan.preview
        mode=self.mode.get_selected()
        self.page=max(0,min(page,(len(rows)-1)//PAGE))
        start=self.page*PAGE
        if self.plan:headers=['RULE' if mode==2 else 'ORIGINAL NAME','BEFORE','PROPOSED']
        elif mode==2:headers=['RULE','FUTURE IMPORTS']
        elif mode:headers=['DISPLAY NAME','ORIGINAL GROUP','CHANNELS']
        else:headers=['CHANNEL','GROUP','PROVIDER']
        wide=not self.plan and mode!=2
        self.headings.set_margin_end(32)
        if wide:self.headings.append(Gtk.Box(width_request=20))
        self.headings.append(columns(*(label(title,'cap',True) for title in headers),wide=wide))
        if not self.plan:
            end=label('ACTION' if mode==2 else 'STATUS','cap')
            end.set_size_request(90,-1);self.headings.append(end)
        for r in rows[start:start+PAGE]:
            line=style(box(False,10),'editor-line')
            if isinstance(r,pl.InvalidName):
                item=r.item
                names=add(box(True,2),cell(item.original,'channel'))
                if not mode:
                    source=self.app.playlists.get(item.provider,{}).get('name','Primary')
                    names.append(cell(f'{source} · {item.group}','muted'))
                proposal=r.proposed.replace('\0','␀') or '(empty)'
                detail=add(box(True,2),cell('Skipped · '+r.reason,'editor-error'),cell(proposal,'muted'))
                line.append(columns(names,cell(item.name,'muted'),detail))
            elif self.plan:
                name,old,new=r
                line.append(columns(cell(name,'channel'),cell(old,'muted'),cell(new,'live')))
            elif mode==2:
                key,rule=r
                add(line,columns(cell(pl.describe(rule),'channel'),cell(self.scope_text(rule),'muted')),
                    button('Remove',lambda k=key,v=rule:self.remove_rule(k,v)))
            else:
                check=Gtk.CheckButton(active=r.key in self.selected)
                def toggle(w,key=r.key):
                    if w.get_active():self.selected.add(key)
                    else:self.selected.discard(key)
                    self.count()
                check.connect('toggled',toggle)
                names=box(True,2)
                names.append(cell(r.name,'channel'))
                if r.alias and not mode:names.append(cell(r.original,'muted'))
                group=r.original if mode else self.groups[r.group].name
                provider=f'{r.count:,}' if mode else self.app.playlists.get(r.provider,{}).get('name','Primary')
                group_hidden=not mode and self.groups[r.group].hidden
                state=label('Hidden' if r.hidden else 'Group hidden' if group_hidden else 'Edited' if r.alias or r.destination else 'Shown',
                            'muted' if r.hidden else 'live' if r.alias or r.destination else 'num')
                state.set_size_request(90,-1)
                add(line,check,columns(names,cell(group,'muted'),cell(provider,'muted'),wide=True),state)
            self.table.append(line)
        if not rows:
            self.table.append(multiline('No changes. Go back to adjust the edit.' if self.plan else 'No saved rules. Choose Channels and tick Save for future imports when previewing a change.' if mode==2 else 'No matches. Try clearing the filters.'))
        self.previous.set_sensitive(start>0);self.next.set_sensitive(start+PAGE<len(rows))
        self.position.set_text(f'{start+1:,} – {min(start+PAGE,len(rows)):,} of {len(rows):,}' if rows else '0 results')
        self.scroller.get_vadjustment().set_value(0)
        self.count()

    def preview(self):
        group_mode=self.mode.get_selected()==1
        provider,group,term=self.current_scope()
        action=pl.CODES[self.action.get_selected()]
        value=self.value.get_text() if action in ('move','rename','replace') else ''
        if action=='move' and self.destination.get_selected():value=self.group_keys[self.destination.get_selected()]
        rule=pl.spec(action,self.find_text.get_text() if action=='replace' else '',value,
                     self.regex.get_active(),[k for k,w in self.options.items() if w.get_active()],provider,group,term)
        save=self.keep.get_visible() and self.keep.get_active()
        keys=[r.key for r in self.rows if r.key in self.selected]
        def ready(plan):
            unit='groups' if group_mode and action not in ('move','return') else 'channels'
            message=(f'{plan.title}\n\n{plan.processed:,} {unit} processed\n'
                     f'{plan.valid:,} valid changes\n{plan.unchanged:,} unchanged\n'
                     f'{len(plan.errors):,} invalid names')
            if plan.errors:message+='\n\nSkipped items keep their current names.'
            if save and plan.changes:message+='\n\nAlso save a rule for all new matching channels.\n'+self.scope_text(rule)
            self.show_plan(plan,message)
        self.run(lambda:pl.preview(self.channels,self.groups,keys,group_mode,rule,save),ready,'Preparing preview…')

    def show_plan(self,plan,message):
        self.errors_only.set_active(False)
        self.plan=plan
        self.apply_btn.set_sensitive(bool(plan.changes))
        self.apply_btn.set_label('Apply valid changes' if plan.errors else 'Apply changes')
        self.summary.set_text(message)
        self.layout();self.draw(0)
        self.note.set_text('Invalid names appear first. Applying saves all valid changes, even when filtered.'
                           if plan.errors and plan.valid else 'No valid changes to apply.' if not plan.changes
                           else 'Only changes appear here. Provider data stays unchanged.')

    def cancel(self):
        self.plan=None;self.layout();self.draw(0)
        self.note.set_text('Preview cancelled. No changes applied.')

    def remove_rule(self,key,rule):
        plan=pl.Plan('Remove rule',[('edit_rules',key,json.dumps(rule),None)],[(pl.describe(rule),self.scope_text(rule),'Remove rule')])
        self.show_plan(plan,'Remove this rule from future imports? Existing channel edits will stay in place.')

    def save(self,fn,message):
        def work():
            with closing(library.db('settings')) as c:fn(c)
        def saved(_):
            self.app.undo_actions.clear();self.app.update_undo()
            self.app.reload_edits()
            self.reload(message)
        self.run(work,saved,'Saving local changes…')

    def apply(self):
        plan=self.plan
        if not plan or not plan.changes:return
        message=(f'{plan.valid:,} changes applied · {plan.unchanged:,} unchanged · {len(plan.errors):,} invalid names skipped.'
                 if plan.errors else 'Playlist changes saved.')
        self.save(lambda c:pl.commit(c,plan),message)

    def history(self,undo):
        self.save(lambda c:pl.history(c,undo),'Change undone.' if undo else 'Change reapplied.')
