# SPDX-License-Identifier: GPL-3.0-or-later
"""One recording slot, shared by calendar previews and the live scheduler."""
from datetime import datetime,timedelta
from bisect import bisect_left
import shutil
import os
import time

from gi.repository import Gtk,GLib
from widgets import add,box,label,button,scroll,style
from station import clear,clock,multiline
from housekeeping import inventory,GIB

PRIORITIES=('Low','Normal','High')
RESERVE=128*1024*1024


def advance(job):
    if not job['repeat']:return None
    delta=timedelta(days=(0,1,7)[job['repeat']])
    # Keep the intended local times even if a spring-forward gap normalises
    # one occurrence into the next hour. Do not let the following day drift.
    times={}
    shifts={}
    for key in ('start','end'):
        wall=datetime.fromtimestamp(job[key]).replace(fold=0)+delta
        wall-=timedelta(seconds=job.get('dst_shift',{}).get(key,0))
        times[key]=int(wall.timestamp())
        shifts[key]=int((datetime.fromtimestamp(times[key])-wall).total_seconds())
    if times['end']<=times['start']:
        duration=max(1,job['end']-job['start'])
        times['end']=times['start']+duration
        shifts['end']=int((datetime.fromtimestamp(times['end'])-wall).total_seconds())
    result=dict(job,**times)
    if any(shifts.values()):result['dst_shift']=shifts
    else:result.pop('dst_shift',None)
    return result


def occurrences(job,start,end):
    while job and job['end']<=start:job=advance(job)
    while job and job['start']<end:
        yield job
        job=advance(job)


def overlap(a,b):
    return a['start']<b['end'] and b['start']<a['end']


def conflict(a,b):
    start=max(a['start'],b['start'])
    end=start+8*86400
    return any(overlap(x,y) for x in occurrences(a,start,end) for y in occurrences(b,start,end))


def plan(jobs,start,end):
    """Return (occurrence, original job, blocking occurrence or None) for each visible slot."""
    # Expand adjacent days too, so a programme crossing midnight competes on both dates.
    candidates=[(slot,j) for j in jobs for slot in occurrences(j,start-86400,end+86400)]
    accepted=[];starts=[];result=[]
    for slot,job in sorted(candidates,key=lambda r:(-r[0].get('priority',1),r[0]['start'])):
        # Accepted intervals never overlap. Only the adjacent ones can block a slot.
        i=bisect_left(starts,slot['start'])
        winner=next((other for other in accepted[max(0,i-1):i+1] if overlap(slot,other)),None)
        if not winner:
            starts.insert(i,slot['start']);accepted.insert(i,slot)
        if slot['end']>start and slot['start']<end:result.append((slot,job,winner))
    return sorted(result,key=lambda r:r[0]['start'])


def exit_summary(jobs,pending,now):
    upcoming=sorted([j for j in jobs if j['end']>now and j['start']<=now+900],key=lambda j:j['start'])
    if pending:upcoming.insert(0,pending[0])
    if not upcoming:return ''
    details=[]
    for job in upcoming[:4]:
        clash=any(job is not other and overlap(job,other) for other in upcoming)
        details.append(time.strftime('%H:%M',time.localtime(job['start']))+'   '+job['title']+('   ·   Conflict' if clash else ''))
    if len(upcoming)>4:details.append(f'And {len(upcoming)-4} more')
    return '\n'.join(details)


def measured_rate(app,key):
    if app.playing and app.playing[0]==key and app.player.pipe:
        rate=app.player.pipe.bitrate
        if rate>0:return rate
    row=app.state.execute('select bits/samples from health where k=? and samples>0',(key,)).fetchone()
    if not row:row=app.state.execute('select rate from seen_video where k=?',(key,)).fetchone()
    return row[0] if row and row[0]>0 else 0


def estimate(rate,seconds):
    return int(rate*max(0,seconds)/8)


def available(app):
    try:
        parent=next(x for x in (app.rec_dir,*app.rec_dir.parents) if x.exists())
        if not parent.is_dir() or not os.access(parent,os.W_OK|os.X_OK):return 0
        free=shutil.disk_usage(parent).free-RESERVE
        if app.prefs['quota']:
            free=min(free,app.prefs['quota']*GIB-inventory(app.archive,app.rec_dir,app.prefs,time.time())[0])
        return max(0,free)
    except (OSError,StopIteration):return 0


def forecast(app,key,seconds,free=None):
    rate=measured_rate(app,key)
    size=estimate(rate,seconds)
    free=available(app) if free is None else free
    text=f'≈ {size/1048576:,.0f} MiB at {rate/1e6:.2f} Mb/s' if rate else 'Size unknown until bitrate is measured'
    low=not free or size>free
    return text+('  ·  Insufficient space or quota' if low else ''),low


def retry(job,now,limit,delay):
    """Create a one-off retry only if the original programme still has time remaining."""
    attempt=job.get('attempt',0)+1
    start=int(now)+delay
    if attempt>limit or start>=job['end']:return None
    return dict(job,attempt=attempt,repeat=0,start=start)


class Planner:
    def cancel_schedule(self,job):
        self.jobs.remove(job)
        if job.get('series') and job.get('episode'):
            skipped=self.read('skipped_episodes',[])
            self.write('skipped_episodes',[job['episode'],*skipped[:1999]])
        self.write('record_schedule',self.jobs)

    def calendar_dialog(self):
        d,p=self.dialog('Recording calendar',1000,650)
        calendar=Gtk.Calendar()
        mode=Gtk.DropDown.new_from_strings(['Selected day','Next 30 days','Conflicts'])
        cards=box(True,8)
        date_label=label('','channel',True)
        note=multiline('High priority wins, then earlier starts. Equal times use queue order. Active recordings always finish first.')
        def today():
            calendar.select_day(GLib.DateTime.new_now_local());mode.set_selected(0);draw()
        page=0
        def turn(step):
            nonlocal page
            page+=step;draw()
        prev=button('‹',lambda:turn(-1))
        nxt=button('›',lambda:turn(1))
        def draw(*_):
            nonlocal page
            if _:page=0
            clear(cards)
            date=calendar.get_date()
            day=datetime(date.get_year(),date.get_month(),date.get_day_of_month())
            view=mode.get_selected()
            now=time.time()
            start=now if view else day.timestamp()
            end=now+30*86400 if view else (day+timedelta(days=1)).timestamp()
            month=day.replace(day=1)
            following=(month+timedelta(days=32)).replace(day=1)
            calendar.clear_marks()
            for j in self.jobs:
                for occurrence in occurrences(j,month.timestamp(),following.timestamp()):
                    mark=max(month,datetime.fromtimestamp(occurrence['start']))
                    calendar.mark_day(mark.day)
            rows=plan(self.jobs,start,end)
            free=available(self);count=0
            winners={id(w) for _,_,w in rows if w}
            for slot,job,winner in rows:
                a,b=slot['start'],slot['end']
                live=self.playing and self.playing[0]!=slot['key']
                busy=(self.capture and (not self.capture['end'] or self.capture['end']>a)) or (self.pending_job and self.pending_job[0]['end']>a)
                warning=('Recorder already in use' if busy else 'Skipped for '+winner['title'] if winner else
                         'Would switch live channel' if live else '')
                if view==2 and not warning and id(slot) not in winners:continue
                count+=1
                if not page*40<count<=page*40+40:continue
                size,low=forecast(self,slot['key'],b-a,free)
                priority=Gtk.DropDown.new_from_strings(PRIORITIES)
                priority.set_selected(job.get('priority',1))
                def change(w,_,j=job):
                    if j not in self.jobs:return
                    j['priority']=w.get_selected()
                    self.write('record_schedule',self.jobs);draw()
                priority.connect('notify::selected',change)
                def cancel(j=job):
                    if j in self.jobs:
                        self.cancel_schedule(j)
                    draw()
                text=add(box(True,3),label(slot['title'],'channel',True),label(slot['channel'],'live',True),
                         label(clock(a)+' – '+clock(b),'muted',True),label(size,'recording' if low else 'muted',True))
                if warning:text.append(label(warning,'recording',True))
                if job.get('attempt'):text.append(label(f"Retry {job['attempt']}",'muted'))
                actions=add(box(True,6),priority,button('Cancel repeat' if job['repeat'] else 'Cancel job',cancel))
                cards.append(style(add(box(False,10),text,actions),'recordcard'))
            if page and page*40>=count:
                page-=1;draw();return
            prev.set_sensitive(page>0);nxt.set_sensitive(count>(page+1)*40)
            date_label.set_text((day.strftime('%A %d %B') if not view else ('Next 30 days' if view==1 else 'Conflicts over 30 days'))+
                                f'   ·   {count:,}'+(f'   ·   Page {page+1}' if count>40 else ''))
            if not count:cards.append(multiline('No conflicts detected.' if view==2 else 'No recordings scheduled in this period.'))
        def select(*_):
            mode.set_selected(0);draw(calendar)
        calendar.connect('day-selected',select)
        mode.connect('notify::selected',draw)
        left=add(box(True,10),calendar,button('Today',today),mode,label(self.space(),'live'))
        left.set_valign(Gtk.Align.START)
        add(p,note,add(box(False,18),left,add(box(True,8),add(box(False,6),date_label,prev,nxt),scroll(cards))),
            add(box(False,8),label('Priorities and cancellations apply to the entire repeating schedule.','muted',True),
                button('Refresh',draw),button('Close',d.close)))
        draw();d.present();calendar.grab_focus()
