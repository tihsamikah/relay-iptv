# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline guide coverage and approval-only consolidation."""
from contextlib import closing
import time
from gi.repository import Gtk,GLib
from widgets import label,button,scroll,box,add,background,later,style
from library import ROOT,db,by_key,query,SIZE
from station import clear,multiline
import insights

from versions import CRITERIA,versions_for,recommended,family,sets,apply
import catalog


def coverage(now):
    if not (ROOT/'channels.db').exists():return 0,[]
    with closing(db('settings')) as state:
        overrides={k:(station,minutes*60) for k,station,minutes in state.execute('select * from matches')}
    stations={};names={}
    if (ROOT/'guide.db').exists():
        with closing(db('guide')) as guide:
            stations=dict(guide.execute('select id,max(stop) from epg group by id'))
            for sid,title in guide.execute('select id,name from stations'):
                if stations.get(sid,0)<=now:continue
                for stem in {insights.stem(title),insights.stem(sid)}:
                    if stem:names.setdefault(stem,set()).add(sid)
    missing=[];total=0
    with closing(db('channels')) as channels:
        for key,title,orig in channels.execute('select k,name,id from ch order by name collate nocase'):
            total+=1
            station,offset=overrides.get(key,('',0))
            if stations.get(station or orig,0)+offset>now:continue
            options=names.get(insights.stem(title),set())
            suggestion=next(iter(options)) if len(options)==1 and not station else ''
            missing.append((key,title,suggestion,offset//60))
    return total,missing


class Review:
    def guide_health(self):
        import epg
        from tvguide import choice
        d,p=self.dialog('Guide coverage',990,690)
        data=[];selected={};checks=[];options=[]
        summary=label('Checking local schedules…','channel',True)
        bar=Gtk.ProgressBar()
        mode=choice(['Needs attention','Strong matches','Review suggestions','Prior approvals','Provider','External','Shared','Missing','Expired','All channels','Current only','Gaps in next 6 hours'])
        field=Gtk.SearchEntry(placeholder_text='Search channels',hexpand=True)
        fav=Gtk.CheckButton(label='Favourites')
        filters=[choice([t]) for t in ('All providers','All countries','All groups')]
        for w in filters:w.set_enable_search(True)
        items=box(True,6)
        def apply():
            if not selected:return
            with self.state:
                for k,r in selected.items():
                    sid,ref,shift,prefer=r[8]
                    epg.assign(self.state,k,sid,shift//60,ref,prefer,epg.identity(r[1],r[9]))
            self.next_guide=self.series_due=0;self.update(self.page,True);scan()
        save=button('Approve selected',apply,'primary')
        def count():
            save.set_label(f'Approve selected ({len(selected)})');save.set_sensitive(bool(selected))
        def draw(*_,page=0):
            if len(options)!=3:return
            if _:selected.clear();count()
            clear(items);checks.clear()
            term=field.get_text().casefold()
            limits=[(i+2,values[w.get_selected()]) for i,(values,w) in enumerate(zip(options,filters)) if 0<w.get_selected()<len(values)]
            scope=[r for r in data if (not fav.get_active() or r[5]) and term in r[1].casefold() and all(r[i]==v for i,v in limits)]
            from collections import Counter
            totals=Counter(r[6] for r in scope)
            n=len(scope);good=n-totals['Missing']-totals['Expired']
            bar.set_fraction(good/n if n else 0)
            bar.set_show_text(True)
            bar.set_text(f'{100*good/n if n else 0:.1f}% covered   ·   {sum(r[-1] for r in scope):,} current only')
            summary.set_text(f'{good:,} / {n:,} covered   ·   '+ '   ·   '.join(f'{totals[t]:,} {t.lower()}' for t in ('Provider','External','Shared','Missing','Expired'))+f'   ·   {sum(bool(r[8]) for r in scope):,} suggested')
            summary.set_tooltip_text(summary.get_text())
            index=mode.get_selected()
            def include(r):
                if index==0:return r[-1] or r[6] in ('Missing','Expired')
                if index==10:return r[-1]
                if index==11:return r[10] is not None
                if index<=3:return r[7]==['','Strong','Review','Prior approval'][index]
                return index==9 or r[6]==mode.get_selected_item().get_string()
            rows=[r for r in scope if include(r)]
            if page:items.append(button('Previous',lambda:draw(page=page-1)))
            for r in rows[page*50:page*50+50]:
                k,name,provider,country,g,star,status,confidence,suggestion,orig,gap,last=r
                if last:status+=" · Current only"
                if gap is not None:
                    status+=' · Gap '+('now' if gap<=time.time() else time.strftime('%H:%M',time.localtime(gap)))
                line=add(box(False,8),add(box(True,2),label(name,'channel',True),label(g+'   ·   '+status,'muted',True)))
                if suggestion:
                    line.append(label(confidence+'   ·   '+suggestion[0],'live',True))
                    if confidence=='Strong':
                        def mark(w,r=r):
                            if w.get_active():selected[r[0]]=r
                            else:selected.pop(r[0],None)
                            count()
                        check=Gtk.CheckButton(active=k in selected);check.connect('toggled',mark)
                        checks.append(check);line.append(check)
                def review(key=k,s=suggestion):
                    row=by_key(key)
                    if row:self.listings(row,scan,s)
                line.append(button('Review' if suggestion else 'Assign EPG',review));items.append(line)
            if (page+1)*50<len(rows):items.append(button('More',lambda:draw(page=page+1)))
            if not rows:items.append(label('No channels in this view.','muted'))
        def ready(rows):
            data[:]=rows;selected.clear();count()
            if not options:
                for i,w in enumerate(filters):
                    values=sorted({r[i+2] for r in rows if r[i+2]},key=str.casefold)
                    titles=[self.playlists.get(v,{}).get('name','Primary') if not i else v for v in values]
                    w.set_model(Gtk.StringList.new([w.get_selected_item().get_string(),*titles]))
                    options.append(['',*values])
            draw();recheck.set_sensitive(True)
        def scan():
            def work():
                try:later(ready,epg.coverage(time.time()))
                except Exception:
                    later(summary.set_text,'Refresh the playlist and guide to check coverage.')
                    later(recheck.set_sensitive,True)
            recheck.set_sensitive(False);save.set_sensitive(False);background(work)
        recheck=button('Recheck',scan)
        guides=[f for f in self.feeds if f['kind']=='guide']
        if guides:
            source=choice([f['name'] for f in guides])
            source.set_hexpand(True)
            message=Gtk.Label(xalign=0,wrap=True)
            refresh=button('Refresh guide',lambda:refresh_one())
            def show_status(*_):
                f=guides[source.get_selected()]
                line,warning=catalog.guide_status(f,self.horizons if self.read('smart_epg',True) else {},time.time())
                message.set_text(line+('   ·   '+warning if warning else '')+('   ·   '+f['error'] if f.get('error') else ''))
                refresh.set_sensitive(f['enabled'] and not self.busy)
            def refresh_one():
                if self.busy:return
                f=guides[source.get_selected()]
                self.load([('guide',f['path'])])
                message.set_text('Refreshing guide…');refresh.set_sensitive(False)
                def finished():
                    if not d.get_visible():return False
                    if self.busy:return True
                    guides[:]=[f for f in self.feeds if f['kind']=='guide']
                    show_status();scan();return False
                GLib.timeout_add(400,finished)
            source.connect('notify::selected',show_status)
            add(p,add(box(False,8),source,refresh),message)
            show_status()
        add(p,summary,bar,add(box(False,8),field,mode,fav),add(box(False,8),*filters),scroll(items),
            add(box(False,8),recheck,label('Review regional and +1 variants individually.','muted',True),
                button('Select strong on page',lambda:[w.set_active(True) for w in checks]),save))
        for w in [*filters,mode]:w.connect('notify::selected',draw)
        field.connect('search-changed',draw);fav.connect('toggled',draw)
        scan();d.present()

    def expand_versions(self,anchor,row):
        keys=family(self.state,row[0])
        rows=versions_for('',self.playlists,self.prefs['rank_by'],self.read('rank_language',''),keys)
        order={k:i+1 for i,(k,) in enumerate(self.state.execute(
            'select alt from alternatives where k=? order by priority',(keys[0],)))}
        popup=Gtk.Popover()
        popup.set_parent(anchor)
        popup.connect('closed',lambda w:w.unparent() if w.get_parent() else None)
        body=box(True,6,8)
        items=box(True,4)
        def choose(key):
            popup.popdown()
            self.play(by_key(key))
        for _,key,title,detail in sorted(rows,key=lambda r:0 if r[1]==keys[0] else order.get(r[1],99999)):
            tag='Preferred' if key==keys[0] else f'Fallback {order[key]}' if key in order else 'Manual'
            b=button('',lambda k=key:choose(k),'flat')
            b.set_child(add(box(True,3),label(title+'   ·   '+tag,'channel',True),label(detail,'muted',True)))
            b.set_tooltip_text(detail)
            items.append(b)
        view=scroll(items);view.set_min_content_width(405);view.set_min_content_height(min(300,64*len(rows)))
        add(body,label('CHANNEL VERSIONS','cap'),view,
            button('Manage versions',lambda:(popup.popdown(),self.versions(row))))
        popup.set_child(body);popup.popup()

    def versions(self,row=None):
        d,p=self.dialog('Channel versions',825,665)
        field=Gtk.SearchEntry(placeholder_text='Find a channel set',hexpand=True)
        mode=Gtk.DropDown.new_from_strings(['Suggestions','Grouped','Excluded'])
        sort=Gtk.DropDown.new_from_strings(CRITERIA);sort.set_selected(self.prefs['rank_by'])
        lang=Gtk.Entry(text=self.read('rank_language',''),placeholder_text='Language',width_chars=9)
        items=box(True,7);note=label('','muted',True)
        changes=[]
        undo=button('Undo',lambda:revert())
        selected={}
        save=button('Review selected',lambda:preview(),'primary')
        header=add(box(False,7),mode,field,sort,lang)
        def refresh():
            self.update(self.page,True);self.count_visibility();self.next_guide=0
        def commit(groups,**options):
            if self.busy:note.set_text('Wait for the library refresh to finish.');return
            members={k for group in groups for k in group}
            if members and len(catalog.source_map(list(members)))!=len(members):
                note.set_text('Availability changed. Review the set again.');return
            try:edit=apply(self.state,groups,**options)
            except ValueError as exc:note.set_text(str(exc));return
            changes.append(edit);refresh();draw()
            note.set_text('Changes saved. You can undo them while this window is open.')
        def revert():
            if changes:
                try:changes[-1].undo(self.state)
                except ValueError as exc:note.set_text(str(exc));return
                changes.pop();refresh();draw()
                note.set_text('Last change undone.')
        def start_detail(records,preferred=None):
            def complete(groups,**options):
                header.set_visible(True)
                commit(groups,**options)
            header.set_visible(False);undo.set_sensitive(False);save.set_visible(False)
            self.version_editor(items,note,records,preferred,complete,draw)
        def open_set(key):
            if mode.get_selected()==1:
                keys=family(self.state,key)
                records=versions_for('',self.playlists,sort.get_selected(),lang.get_text(),keys)
                if len(records)!=len(keys):note.set_text('Re-enable unavailable sources to edit this group.');return
                start_detail(records,key)
            else:
                records=versions_for(key,self.playlists,sort.get_selected(),lang.get_text())
                if records:start_detail(records)
        def preview():
            if not selected:return
            groups=[]
            clear(items);header.set_visible(False);undo.set_sensitive(False);save.set_visible(False)
            items.append(button('‹  Back',draw))
            for stem in selected:
                rows=versions_for(stem,self.playlists,sort.get_selected(),lang.get_text())
                if len(rows)<2:continue
                groups.append([r[1] for r in rows])
                items.append(label(stem,'live',True))
                for i,(_,key,title,detail) in enumerate(rows):
                    items.append(label(('Preferred   ' if i==0 else '                 ')+title+'   ·   '+detail,'',True))
            note.set_text('The first version in each set becomes preferred. Guides and fallback permissions stay unchanged.')
            if groups:items.append(button(f'Group {len(groups)} sets',lambda:commit(groups),'primary'))
        def draw(*_,page=0):
            clear(items);selected.clear();header.set_visible(True)
            undo.set_sensitive(bool(changes));save.set_sensitive(False);save.set_visible(mode.get_selected()==0)
            if not (ROOT/'channels.db').exists():note.set_text('Import a playlist first.');return
            results=sets(mode.get_selected(),field.get_text().strip(),page)
            note.set_text('Open a set to edit it, or tick sets to preview together.' if results else 'No matching sets in this view.')
            if page:items.append(button('Previous',lambda:draw(page=page-1)))
            for key,name,n in results[:50]:
                line=box(False,6)
                if mode.get_selected()==2:
                    add(line,label(name,'channel',True),button('Allow suggestions',lambda k=key:commit([],restore=[k])))
                else:
                    if mode.get_selected()==0:
                        check=Gtk.CheckButton()
                        def toggle(w,k=key):
                            if w.get_active():selected[k]=True
                            else:selected.pop(k,None)
                            save.set_sensitive(bool(selected))
                        check.connect('toggled',toggle);line.append(check)
                    b=button('',lambda k=key:open_set(k),'flat')
                    b.set_child(add(box(False,8),label(name,'channel',True),label(f'{n} versions   ›','muted')))
                    line.append(b)
                items.append(line)
            if len(results)>50:items.append(button('More',lambda:draw(page=page+1)))
        def save_order(*_):
            self.prefs['rank_by']=sort.get_selected()
            self.write('rank_language',lang.get_text().strip());draw()
        add(p,header,scroll(items),add(box(False,7),note,undo,save))
        field.connect('search-changed',lambda *_:draw() if header.get_visible() else None)
        mode.connect('notify::selected',draw);sort.connect('notify::selected',save_order)
        lang.connect('changed',save_order)
        draw()
        if row:
            keys=family(self.state,row[0])
            records=versions_for('',self.playlists,sort.get_selected(),lang.get_text(),keys)
            if len(records)==len(keys):start_detail(records,keys[0])
            else:note.set_text('Re-enable unavailable sources to edit this group.')
        d.present()

    def version_editor(self,items,note,records,preferred,commit,back):
        clear(items)
        keys=[r[1] for r in records]
        root=preferred or keys[0]
        excluded=set()
        cards=box(True,6);results=box(True,4);priority=box(True,4)
        share=Gtk.CheckButton(label='Copy the preferred guide ID and time correction to these versions')
        search=Gtk.SearchEntry(placeholder_text='Add a differently named channel',hexpand=True)
        approvals=[]
        def load_order():
            approvals[:]=[k for k, in self.state.execute('select alt from alternatives where k=? order by priority',(root,))]
        def move(key,delta):
            i=approvals.index(key)
            if 0<=i+delta<len(approvals):
                approvals.insert(i+delta,approvals.pop(i));draw_order()
        def draw_order():
            clear(priority)
            for i,key in enumerate(approvals):
                channel=by_key(key)
                title=channel[1] if channel else 'Unavailable'
                owner=self.playlists.get(catalog.source_map([key]).get(key),{}).get('name','')
                priority.append(add(box(False,6),label(f'{i+1}.  {title}   ·   {owner}','',True),
                    button('↑',lambda k=key:move(k,-1)),button('↓',lambda k=key:move(k,1)),
                    button('Remove',lambda k=key:approve(k))))
            if not approvals:priority.append(label('No automatic switches approved.','muted'))
        def approve(key):
            if key in approvals:approvals.remove(key)
            else:approvals.append(key)
            paint()
        def prefer(key):
            nonlocal root
            root=key;load_order();share.set_active(False);paint()
            note.set_text('Showing the saved fallback order for this preferred stream.')
        def exclude(key):
            if key in excluded:excluded.remove(key)
            else:excluded.add(key)
            paint()
        def paint():
            clear(cards)
            suggested=recommended(records,self.prefs['rank_by'])
            for i,(_,key,title,detail) in enumerate(records):
                tag='Excluded' if key in excluded else 'Preferred' if root==key else ''
                if not i and suggested and key not in excluded:tag+='   ·   Suggested'
                titleline=add(box(False,6),label(title,'channel',True),label(tag.strip(' ·'),'live'))
                if key!=root:
                    if key not in excluded:
                        add(titleline,button('Prefer',lambda k=key:prefer(k)),
                            button('Revoke' if key in approvals else 'Approve fallback',lambda k=key:approve(k)))
                    titleline.append(button('Include' if key in excluded else 'Exclude',lambda k=key:exclude(k)))
                info=label(detail,'muted',True);info.set_tooltip_text(detail)
                cards.append(style(add(box(True,5),titleline,info),'recordcard'))
            draw_order()
        def find(*_,page=0):
            clear(results)
            term=search.get_text().strip()
            if len(term)<2:return
            found,total,page,_=query('Saved',None,term,page,lambda:True)
            if page:results.append(button('Previous matches',lambda:find(page=page-1)))
            refs=catalog.source_map([r[0] for r in found])
            def insert(k):
                if len(family(self.state,k))>1:
                    note.set_text('Ungroup that channel first.');return
                updated=versions_for('',self.playlists,self.prefs['rank_by'],self.read('rank_language',''),keys+[k])
                if len(updated)!=len(keys)+1:
                    note.set_text('Channel availability changed. Reopen this set.');return
                keys.append(k)
                records[:]=updated
                search.set_text('');clear(results);paint()
            for key,title,*_ in found:
                if key in keys:continue
                owner=self.playlists.get(refs.get(key),{}).get('name','')
                results.append(button('+  '+title+'   ·   '+owner,lambda k=key:insert(k),'flat'))
            if total>(page+1)*SIZE:results.append(button('More matches',lambda:find(page=page+1)))
            if not results.get_first_child():results.append(label('No additional matches.','muted'))
        def submit():
            group=[root]+[k for k in keys if k!=root and k not in excluded]
            mapping=None
            if share.get_active():
                row=by_key(root)
                if not row:return
                sid,offset=insights.remap(self.state,root,row[3])
                if not sid:note.set_text('Assign a guide to the preferred channel first.');return
                mapping=(sid,offset//60)
            commit([group],exclude=excluded,fallbacks=approvals,share=mapping)
        add(items,button('‹  All sets',back),cards,search,results,label('APPROVED FALLBACK ORDER','cap'),
            priority,share,multiline('Exclusion hides a version from grouping suggestions. Remove it from the fallback order separately to revoke permission. Changing the preferred stream loads its own saved order.'))
        actions=box(False,8)
        if preferred and len(keys)>1:
            actions.append(button('Ungroup saved versions',lambda:commit([[k] for k in family(self.state,preferred)])))
        actions.append(button('Save versions',submit,'primary'));items.append(actions)
        search.connect('search-changed',find)
        note.set_text('Only explicitly approved fallbacks may play automatically.')
        load_order();paint()
