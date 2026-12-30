# SPDX-License-Identifier: GPL-3.0-or-later
"""Minute buckets of numeric playback measurements, never media."""
import time
from contextlib import closing
from gi.repository import Gtk
from library import db,by_key
from widgets import add,box,label,button,scroll
import insights

def totals(c,days,now):
    return c.execute('''select k,sum(good),sum(stalled),sum(failures),sum(bits),
        sum(samples),sum(episodes),sum(drops) from quality where t>=?
        group by k order by sum(good+stalled) desc''',(int(now-days*86400)//60*60,)).fetchall()


def reliable(records):
    eligible=[r for r in records if r[1]+r[2]>=60]
    return max(eligible,key=lambda r:(r[1]/(r[1]+r[2]+r[3]),-r[3],r[1])) if len(eligible)>1 else None


def approved_order(state,key,smart):
    rows=state.execute('''select a.alt,coalesce(h.good,0),coalesce(h.stalled,0),coalesce(h.failures,0)
        from alternatives a left join health h on h.k=a.alt where a.k=? order by a.priority''',(key,)).fetchall()
    if smart:
        # Preserve the user's tie order. Leave untested versions in their original slots.
        ranked=iter(sorted((r for r in rows if r[1]+r[2]>=60),key=lambda r:-r[1]/(r[1]+r[2]+r[3])))
        rows=[next(ranked) if r[1]+r[2]>=60 else r for r in rows]
    return [r[0] for r in rows]


class Quality:
    def log_quality(self,key,event,rate):
        bucket=int(time.time())//60*60
        session=(key,self.player.generation)
        if event=='playing' and (session!=getattr(self,'measured',None) or time.monotonic()-self.measured_time>=60) and hasattr(self.player,'text'):
            height=int(self.player.get('height'))
            if height>0:
                self.measured=session;self.measured_time=time.monotonic()
                lang=self.player.text('current-tracks/audio/lang')
                with self.state:self.state.execute('insert or replace into seen_video values(?,?,?,?,?)',
                    (key,height,max(0,self.player.get('container-fps')),max(0,rate),lang[:32]))
        if session!=getattr(self,'quality_session',None):
            self.quality_session=session;self.last_drop=0;self.was_stalled=False
        if self.bucket and self.bucket[:2]!=(key,bucket):self.flush_quality()
        if not self.bucket:self.bucket=[key,bucket,0,0,0,0.,0,0,0]
        b=self.bucket
        if event=='playing':
            b[2]+=1
            if rate>0:b[5]+=rate;b[6]+=1
        if event=='stalled':
            b[3]+=1;b[7]+=int(not self.was_stalled)
        self.was_stalled=event=='stalled'
        drops=int(self.player.get('frame-drop-count'))
        if drops>=0:b[8]+=max(0,drops-self.last_drop);self.last_drop=drops
        if event=='failure':b[4]+=1;self.flush_quality()

    def flush_quality(self):
        if not self.bucket:return
        key,t,good,stalls,failures,bits,samples,episodes,drops=self.bucket
        with self.state:
            self.state.execute('''insert into quality values(?,?,?,?,?,?,?,?,?)
              on conflict(k,t) do update set good=good+excluded.good,stalled=stalled+excluded.stalled,
              failures=failures+excluded.failures,bits=bits+excluded.bits,samples=samples+excluded.samples,
              episodes=episodes+excluded.episodes,drops=drops+excluded.drops''',self.bucket)
            self.state.execute('''insert into health values(?,?,?,?,?,?) on conflict(k) do update set
              good=good+excluded.good,stalled=stalled+excluded.stalled,failures=failures+excluded.failures,
              bits=bits+excluded.bits,samples=samples+excluded.samples''',(key,good,stalls,failures,bits,samples))
            self.state.execute('delete from quality where t<?',(t-30*86400,))
        self.bucket=None

    def health_dialog(self):
        self.flush_quality()
        d,p=self.dialog('Playback quality',720,565)
        period=Gtk.DropDown.new_from_strings(['24 hours','7 days','30 days','All time'])
        items=box(True,5)
        note=label('Select a channel to compare alternatives. Pauses and startup are excluded.','muted')
        providers=Gtk.CheckButton(label='By provider')
        add(p,add(box(False,10),label('Viewing history','channel',True),providers,period),note,scroll(items))
        def draw(page=0,focus=None):
            while w:=items.get_first_child():items.remove(w)
            idx=period.get_selected()
            records=totals(self.state,(1,7,30)[idx],time.time()) if idx<3 else self.state.execute(
                'select *,null,null from health order by good+stalled desc').fetchall()
            if providers.get_active():
                grouped={}
                with closing(db('channels')) as c:
                    has_provider=any(r[1]=='provider' for r in c.execute('pragma table_info(ch)'))
                    for key,good,stalled,failures,*_ in records:
                        feed=c.execute('select provider from ch where k=? limit 1',(key,)).fetchone() if has_provider else None
                        name=self.playlists.get(feed[0],{}).get('name','Unknown') if feed else 'Other'
                        stats=grouped.setdefault((name,feed),[0,0,0])
                        stats[0]+=good;stats[1]+=stalled;stats[2]+=failures
                for (name,_),(good,stalled,failures) in sorted(grouped.items(),key=lambda x:x[0][0]):
                    pct=f'{good/(good+stalled):.2%}' if good+stalled else '—'
                    items.append(add(box(True,4,8),label(name,'channel'),label(f'{pct} playing   ·   {stalled} s stalled   ·   {failures} interruptions','muted')))
                if not grouped:items.append(label('No measurements in this period.','muted'))
                return
            best=None
            if focus:
                keys={focus}
                keys.update(k for k, in self.state.execute('select alt from alternatives where k=?',(focus,)))
                with closing(db('channels')) as c:keys.update(r[0] for r in insights.suggestions(c,focus))
                records=[r for r in records if r[0] in keys]
                best=reliable(records)
                add(items,add(box(False,8),button('‹  All channels',lambda:draw()),
                    button('Manage alternatives',lambda:self.alternatives(by_key(focus)))))
                items.append(label('Recommendation requires 60 measured seconds on at least two versions.','muted'))
            if not records:items.append(label('No samples in this period. Watch a channel with health recording enabled.','muted'))
            if page:items.append(button('Previous',lambda:draw(page-1,focus)))
            with closing(db('channels')) as c:
                for r in records[page*40:page*40+40]:
                    row=c.execute('select name from ch where k=? limit 1',(r[0],)).fetchone()
                    if not row:continue
                    name=('★  Recommended   ·   ' if r==best else '')+row[0]
                    b=button('',lambda k=r[0]:draw(0,k),'flat')
                    desc=add(box(True,3),label(name,'live' if r==best else 'channel',True),
                             label(insights.describe(r[1:6]),'muted',True))
                    if idx<3:desc.append(label(f'{r[6]} buffering events   ·   ~{r[2]} s buffering   ·   {r[7]} frames dropped','muted',True))
                    b.set_child(desc);items.append(b)
            if len(records)>(page+1)*40:items.append(button('More',lambda:draw(page+1,focus)))
        providers.connect('toggled',lambda *_:draw())
        period.connect('notify::selected',lambda *_:draw());draw();d.present()
