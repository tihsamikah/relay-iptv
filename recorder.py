# SPDX-License-Identifier: GPL-3.0-or-later
"""One recorder sharing the active demuxer. Schedules use local wall time."""
from contextlib import closing
from planner import available,Planner,PRIORITIES,RESERVE,advance,conflict,overlap,plan,forecast,retry
import json,os,re,shutil,subprocess,time
from pathlib import Path
from gi.repository import Gtk,GLib,Gio
from widgets import add,box,button,label,scroll,background,later,style
from library import db,ROOT,by_key
from playback import bridge,Player
from station import clock,clear,multiline
from controls import duration
import epg, insights
from housekeeping import episode,legacy_episode

REPEATS=('Once','Daily','Weekly')
def reserve(folder,channel,title):
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    if shutil.disk_usage(folder).free<RESERVE:raise OSError('Low space')
    safe=re.sub(r'[^\w .()-]+','_',channel+' - '+title).strip(' .').encode()[:165].decode(errors='ignore')
    stem=time.strftime('%Y-%m-%d %H-%M-%S')+' '+safe
    for i in range(100):
        path=folder/(stem+(f' ({i})' if i else '')+'.ts')
        try:
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            os.close(fd);return path
        except FileExistsError:continue
    raise OSError('No free filename')


def inspect_file(path):
    try:
        result=subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file',
            '-select_streams','v:0','-show_entries','format=duration:stream=width,height',
            '-of','json',str(path)],stderr=subprocess.DEVNULL,timeout=12)
        info=json.loads(result);video=info['streams'][0]
        return round(float(info['format']['duration'])),f"{video['width']} × {video['height']}"
    except (OSError,ValueError,KeyError,IndexError,subprocess.SubprocessError):return 0,'Unknown'


class Recorder(Planner):
    def init_recorder(self):
        self.jobs=self.read('record_schedule',[])
        self.archive=self.read('archive',[])
        self.capture=None;self.pending_job=None;self.local_window=None;self.finalising=0
        self.warned_jobs=set()
        self.rec_dir=Path(self.read('record_dir',str(Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_VIDEOS) or Path.home()/'Videos')/'Relay IPTV')))
        for item in self.archive:
            if item['status'] in ('Recording','Finalising'):
                if item['status']=='Recording':
                    item['failure']='Relay exited during recording'
                    item['partial']=True
                    if item.get('job'):self.retry_job(item['job'],item['failure'])
                item['status']='Finalising'
                def retry(i=item):
                    seconds,res=inspect_file(i['path'])
                    def done():
                        i['duration']=seconds;i['resolution']=res;i['status']=('Partial' if i.get('partial') else 'Saved') if seconds else 'Interrupted'
                        if not seconds:i.setdefault('failure','No playable video detected')
                        self.log_notice('Recording recovery',i['title']+' · '+i['status'])
                        self.write('archive',self.archive)
                    later(done)
                background(retry)
        self.write('archive',self.archive)
        self.rec_button=button('● Rec',self.record_dialog,'rec','Record live TV')
        self.rec_status=label('','recording',True);self.rec_status.set_visible(False)
        self.rec_status.set_margin_start(14)
        self.foot.prepend(self.rec_status)
        GLib.timeout_add(500,self.rec_tick)

    def programme(self,row):
        station,shift=insights.remap(self.state,row[0],row[3])
        now=int(time.time())
        if station and (ROOT/'guide.db').exists():
            with closing(db('guide')) as c:
                entries=epg.resolve(c,self.state,row[0],row[3],now,now+1)
                if entries:return entries[0]
        return ('Live TV',now,0,'','','')

    def choose_directory(self,display):
        chooser=Gtk.FileDialog(title='Recording directory')
        def chosen(obj,res):
            try:path=obj.select_folder_finish(res).get_path()
            except GLib.Error:return
            if path:
                self.rec_dir=Path(path);self.write('record_dir',path);display.set_text(path)
        chooser.select_folder(self.get_active_window(),None,chosen)

    def record_dialog(self):
        if self.capture:
            return self.guard_recording(lambda:None)
        if not self.playing:return self.recordings()
        if self.pending_job:return self.flash('Scheduled recording starting…')
        row=self.playing;show=self.programme(row)
        d,p=self.dialog('Record live TV',490)
        choices=['Until stopped','For a duration']
        if show[2]>time.time():choices.append('Until the programme ends')
        mode=Gtk.DropDown.new_from_strings(choices)
        length=Gtk.SpinButton.new_with_range(1,1440,1);length.set_value(60)
        length.set_sensitive(False)
        mode.connect('notify::selected',lambda *_:length.set_sensitive(mode.get_selected()==1))
        folder=label(str(self.rec_dir),'muted',True);folder.set_tooltip_text(str(self.rec_dir))
        note=multiline(self.space())
        def preview(*_):
            seconds=[3600,length.get_value()*60,show[2]-time.time()][mode.get_selected()]
            text,low=forecast(self,row[0],seconds)
            note.set_text(self.space()+'  ·  '+text+(' per hour' if not mode.get_selected() else ''))
            if low:note.add_css_class('recording')
            else:note.remove_css_class('recording')
        mode.connect('notify::selected',preview);length.connect('value-changed',preview)
        folder.connect('notify::label',preview);preview()
        def start(clip=False):
            if not self.playing or row[0]!=self.playing[0] or self.resolving:return d.close()
            end=[0,time.time()+length.get_value()*60,show[2]][mode.get_selected()]
            clashes=[j for j in self.jobs if j['start']<(end or float('inf')) and j['end']>time.time()]
            if not clip and clashes:
                note.set_text('Conflicts with '+min(clashes,key=lambda j:j['start'])['title']+'. Choose a shorter duration.')
                return
            if self.start_recording(row,show,end,clip):d.close()
            else:note.set_text(getattr(self,'rec_failure','Recorder is busy'))
        clip=button('Save last 90 seconds from RAM',lambda:start(True))
        clip.set_sensitive(bool(self.player.seek_range()))
        add(p,label(row[1],'live',True),label(show[0],'channel',True),mode,
            add(box(False,8),label('Duration in minutes','',True),length),
            add(box(False,6),folder,button('Choose…',lambda:self.choose_directory(folder))),
            note,button('Start recording',start,'primary'),clip,button('Recordings and schedule',self.recordings))
        d.present()

    def space(self):
        try:
            folder=next(f for f in (self.rec_dir,*self.rec_dir.parents) if f.exists())
            return f'{shutil.disk_usage(folder).free/1024**3:.1f} GiB free'
        except (StopIteration,OSError):return 'Storage unavailable'

    def start_recording(self,row,show,end=0,clip=False,scheduled=False):
        """Request a cache dump from the current player. Success means queued, not finalised."""
        p=self.player
        if self.capture:return False
        if self.at_limit():
            self.rec_failure='Recording storage limit reached'
            return False
        self.rec_failure='No buffered packets available'
        if self.capture or not p.pipe or not self.playing or row[0]!=self.playing[0]:return False
        if self.pending_job and self.pending_job[1][0]!=row[0]:return False
        try:
            cache=json.loads(p.text('demuxer-cache-state'))
            span=cache['seekable-ranges'][-1]
            edge=span['end']
            first=max(span['start'],edge-(90 if clip else 2))
            if scheduled:first=max(span['start'],edge-max(2,time.time()-show[1]))
            if edge<=first:return False
            self.rec_failure="Check free space and recording folder permissions"
            if self.rec_dir.exists() and not self.rec_dir.is_dir():
                self.rec_failure='Recording destination is not a folder. Choose a folder in Settings.'
                return False
            path=reserve(self.rec_dir,row[1],show[0])
        except PermissionError:
            self.rec_failure='Recording folder is not writable. Check folder permissions.'
            return False
        except (OSError,IndexError,ValueError,KeyError,TypeError):return False
        self.rec_failure="Recorder could not open the output file"
        if bridge.video_dump(p.handle,str(first).encode(),str(edge).encode() if clip else b'no',bytes(path))<0:
            path.unlink(missing_ok=True);return False
        item=dict(path=str(path),channel=row[1],title=show[0],description=show[3],art=show[5],
                  start=time.time(),duration=0,resolution='',position=0,watched=False,status='Recording')
        if self.pending_job:
            job=self.pending_job[0]
            item['job']=dict(job,repeat=0)
            if job.get('episode'):item['episode']=job['episode']
        self.archive.insert(0,item);self.write('archive',self.archive)
        self.capture=dict(item=item,end=end,clip=clip,scheduled=scheduled,pipe=p.pipe,size=0,changed=time.time(),
                          warnings=p.session.warnings,stalls=p.session.incidents)
        self.announce('Saving buffer' if clip else 'Recording started',row[1]+'  ·  '+show[0])
        self.indicator()
        return True

    def indicator(self):
        active=bool(self.capture)
        self.rec_button.set_label('■ REC' if active else '● Rec')
        self.rec_status.set_visible(active)
        if active:
            c=self.capture;item=c['item']
            status=f"● REC    {duration(time.time()-item['start'])}    {c['size']/1048576:.1f} MiB    {item['channel']}    ·    {self.space()}"
            self.rec_status.set_text(status)
            self.rec_button.set_tooltip_text(status)
        else:self.rec_button.set_tooltip_text('Record live TV')
        self.hud_record.set_label(self.rec_button.get_label())

    def retry_job(self,job,reason):
        nxt=retry(job,time.time(),self.prefs['rec_retries'],self.prefs['rec_delay'])
        if not nxt:return False
        if any(j['key']==nxt['key'] and j['end']==nxt['end'] for j in self.jobs):return False
        self.jobs.append(nxt);self.write('record_schedule',self.jobs)
        self.announce('Recording retry queued',f"{job['title']} · {reason} · attempt {nxt['attempt']} at {clock(nxt['start'])}")
        return True

    def finish_recording(self,interrupted=False,transient=False):
        """End capture and defer file inspection until the writer has had time to finish."""
        c=self.capture
        if not c:return
        if not c['clip'] and self.player.handle and self.player.pipe is c['pipe']:
            bridge.video_dump(self.player.handle,b'no',b'no',b'')
        self.capture=None;self.indicator()
        item=c['item'];item['duration']=round(time.time()-item['start'])
        item['status']='Finalising'
        item['partial']=bool(interrupted)
        if 'warnings' in c and not c['clip']:
            item['timing_warnings']=max(0,self.player.session.warnings-c['warnings'])
            item['buffer_events']=max(0,self.player.session.incidents-c['stalls'])
        if interrupted:item.setdefault('failure','Playback interrupted')
        if transient and item.get('job'):self.retry_job(item['job'],item['failure'])
        self.write('archive',self.archive)
        self.finalising+=1
        def inspected(seconds,res):
            self.finalising-=1
            if seconds:item['duration']=seconds
            item['resolution']=res
            item['status']=('Partial' if interrupted else 'Saved') if seconds else 'Interrupted'
            if item['status']=='Interrupted' and 'failure' not in item:
                item['failure']='Playback interrupted' if interrupted else 'No playable video detected'
            self.write('archive',self.archive)
            self.announce('Recording '+item['status'].lower(),'  ·  '.join(filter(None,(item['channel'],item['title'],item.get('failure')))))
        def inspect():
            time.sleep(.5)
            later(inspected,*inspect_file(item['path']))
        background(inspect)

    def guard_recording(self,then):
        capture=self.capture
        if not capture:return then()
        d,p=self.dialog('Stop recording?',430)
        def confirm():
            d.close()
            if self.capture is capture:
                self.finish_recording();then()
        add(p,label(capture['item']['title'],'channel',True),
            label('The recording will end and the file will be kept.','muted'),
            add(box(False,10),button('Keep recording',d.close),button('Stop recording',confirm,'primary')))
        d.present()

    def rec_tick(self):
        """Advance the recording queue and pending tune without opening a second live player."""
        now=time.time();c=self.capture
        if c:
            try:
                path=Path(c['item']['path']);size=path.stat().st_size
                if size!=c['size']:c.update(size=size,changed=now)
                free=shutil.disk_usage(path.parent).free
                bad=(self.player.pipe is not c['pipe'] or free<RESERVE
                     or now-c['changed']>max(25,self.prefs['stall']+5))
                reason=('Stream closed' if self.player.pipe is not c['pipe'] else 'Low disk space'
                        if free<RESERVE else 'No new video packets')
                if now>=c.get('check',0):
                    c['check']=now+3
                    if self.at_limit():bad=True;reason='Recording storage limit reached'
            except OSError:bad=True;reason='Cannot access the recording file'
            if bad:
                c['item']['failure']=reason
                self.log_notice('Recording stopped',reason)
            done=c['clip'] and c['size'] and now-c['changed']>1
            if bad or done or (not c['clip'] and c['end'] and now>=c['end']):
                self.finish_recording(bool(bad),bad and reason in ('Stream closed','No new video packets'))
                if c['scheduled'] and not bad:self.stop()
            else:self.indicator()
        for job in self.jobs:
            key=(job['key'],job['start'])
            if 0<job['start']-now<=90 and key not in self.warned_jobs:
                self.warned_jobs.add(key)
                alerts=[]
                if self.playing and self.playing[0]!=job['key']:alerts.append('Live channel will switch')
                if any(j is not job and overlap(job,j) for j in self.jobs):alerts.append('Check recording conflicts')
                size,low=forecast(self,job['key'],job['end']-job['start'])
                if low:alerts.append(size)
                if alerts:self.announce('Upcoming recording',job['title']+' · '+' · '.join(alerts))
        due=[j for j in self.jobs if j['start']<=now]
        if due:
            winners={id(job):winner for _,job,winner in plan(self.jobs,now,now+1)}
        for job in due:
            winner=winners.get(id(job))
            self.warned_jobs.discard((job['key'],job['start']))
            self.jobs.remove(job)
            nxt=advance(job)
            while nxt and nxt['start']<=now:
                job=nxt;nxt=advance(job)
            if nxt:self.jobs.append(nxt)
            self.write('record_schedule',self.jobs)
            row=by_key(job['key'])
            if winner:
                self.announce('Recording missed',job['title']+' · Priority conflict with '+winner['title']);continue
            if now>=job['end'] or not row or self.capture or self.pending_job:
                reason=('Programme ended before Relay could start' if now>=job['end'] else
                        'Channel unavailable. Check the playlist' if not row else
                        'Already recording '+self.capture['item']['title'] if self.capture else
                        'Waiting for '+self.pending_job[0]['title']+' to start')
                self.announce('Recording missed',job['title']+'  ·  '+reason);continue
            if job.get('attempt') and ((self.playing and self.playing[0]!=row[0]) or (self.resolving and self.target_key!=row[0])):
                self.announce('Retry cancelled',job['title']+' · Live channel changed');continue
            # A doomed recording must not switch away from a working live channel.
            if not available(self):
                self.announce('Recording missed',job['title']+' · No usable recording space. Check folder, quota and 128 MiB reserve.')
                continue
            tuned=bool(self.playing and self.playing[0]==row[0] and self.player.pipe and not self.resolving)
            if not tuned:
                if not self.win.get_visible():
                    self.player.quiet=True
                    self.win.present()
                    GLib.timeout_add(450,self.return_to_tray)
                self.play(row,force=bool(self.playing and self.playing[0]==row[0] and not self.player.pipe))
            self.rec_failure='Stream failed to start'
            self.pending_job=(job,row,self.request,not tuned,now+min(120,max(15,(job['end']-now)/2)))
        if self.pending_job:
            job,row,request,owned,deadline=self.pending_job
            if request!=self.request or now>=min(job['end'],deadline):
                self.pending_job=None
                reason='Channel changed' if request!=self.request else self.rec_failure
                if reason not in ('Stream failed to start','No buffered packets available') or not self.retry_job(job,reason):
                    self.announce('Recording missed',job['title']+' · '+reason)
                if owned and request==self.request:self.stop()
            elif self.playing and self.playing[0]==row[0] and self.player.pipe:
                show=(job['title'],job['start'],job['end'],job['description'],'',job['art'])
                if self.start_recording(row,show,job['end'],scheduled=owned):
                    self.pending_job=None
                elif self.rec_failure!='No buffered packets available':
                    self.pending_job=None
                    self.announce('Recording missed',job['title']+' · '+self.rec_failure)
                    if owned:self.stop()

        return True

    def return_to_tray(self):
        if self.player.quiet:
            if self.tray_ready:self.win.set_visible(False)
            else:self.win.minimize()
        return False

    def schedule_show(self,station,show,row=None):
        title,start,end,description,_,art=show
        d,p=self.dialog('Schedule recording',530)
        direct=bool(row)
        matches=[row] if row else []
        if not row and station and (ROOT/'channels.db').exists():
            with closing(db('channels')) as c:
                c.execute('attach database ? as s',(str(ROOT/'settings.db'),))
                keys=c.execute("select distinct ch.k from ch left join s.matches m on m.k=ch.k where coalesce(nullif(m.station,''),ch.id)=? limit 40",(station,)).fetchall()
            matches=[r for k, in keys if (r:=by_key(k))]
        if not matches:
            add(p,label('Match this station to a channel first.','muted'),button('Close',d.close));d.present();return
        target=Gtk.DropDown.new_from_strings([r[1][:48] for r in matches])
        repeat=Gtk.DropDown.new_from_strings(list(REPEATS))
        series=Gtk.CheckButton(label='Record series by title on this channel')
        series.connect('toggled',lambda w:repeat.set_sensitive(not w.get_active()))
        before,after=[Gtk.SpinButton.new_with_range(0,90,1) for _ in range(2)]
        before.set_value(self.prefs['pad_before']);after.set_value(self.prefs['pad_after'])
        priority=Gtk.DropDown.new_from_strings(PRIORITIES);priority.set_selected(1)
        note=multiline('Keep Relay open. A scheduled recording will switch the live channel if necessary.')
        estimate=multiline('')
        def preview(*_):
            r=matches[target.get_selected()]
            text,low=forecast(self,r[0],end-start+60*(before.get_value()+after.get_value()))
            estimate.set_text(text+'  ·  '+self.space())
            if low:estimate.add_css_class('recording')
            else:estimate.remove_css_class('recording')
        target.connect('notify::selected',preview)
        for spin in (before,after):spin.connect('value-changed',preview)
        preview()
        def save():
            r=matches[target.get_selected()]
            shift=0 if direct else insights.remap(self.state,r[0],r[3])[1]
            job=dict(key=r[0],channel=r[1],title=title,description=description,art=art,priority=priority.get_selected(),
                     start=int(start+shift-60*before.get_value()),end=int(end+shift+60*after.get_value()),repeat=repeat.get_selected())
            if series.get_active():job['repeat']=0
            if not job['repeat']:
                job['episode']=episode(r[0],title,description,start+shift)
                tokens={job['episode'],legacy_episode(r[0],title,description,start+shift)}
                if any(x.get('episode') in tokens for x in self.jobs):
                    note.set_text('This episode is already scheduled.');return
            if job['end']<=time.time():note.set_text('This programme has ended.');return
            if job['repeat'] and job['end']>advance(job)['start']:note.set_text('The padded recording overlaps its next repeat.');return
            clashes=[x for x in self.jobs if conflict(job,x)]
            if self.capture and (not self.capture['end'] or self.capture['end']>job['start']):
                note.set_text('The current recording overlaps. Stop it first or choose another programme.');return
            def commit(replace=False):
                for x in (clashes if replace else []):
                    if x in self.jobs:self.cancel_schedule(x)
                if series.get_active():
                    job['series']=True
                    rules=[x for x in self.read('series',[]) if (x['key'],x['title'])!=(r[0],title)]
                    rules.append(dict(key=r[0],title=title,priority=job['priority'],lead=60*before.get_value_as_int(),tail=60*after.get_value_as_int()))
                    self.write('series',rules);self.series_due=0
                self.jobs.append(job);self.write('record_schedule',self.jobs);d.close()
                self.announce('Recording scheduled',title+'  ·  '+clock(job['start']))
            warnings=[]
            if job.get('episode') and any(x.get('episode') in tokens and x['status']=='Saved' and Path(x['path']).is_file() for x in self.archive):
                warnings.append('This episode is already in your library. Schedule another copy?')
            if self.playing and self.playing[0]!=job['key']:warnings.append('This will switch away from the current channel if still playing.')
            if self.pending_job and self.pending_job[0]['end']>job['start']:
                note.set_text('Another recording is starting. Review the calendar.');return
            if forecast(self,r[0],job['end']-job['start'])[1]:warnings.append('Estimated size exceeds available space or quota. Recording may stop early.')
            if clashes:
                for slot,source,winner in plan([*self.jobs,job],job['start'],job['end']):
                    if source is job:
                        warnings.append('First showing loses to '+winner['title'] if winner else 'First showing has priority in the queue.')
                        break
                warnings.append('One recorder is available. Keep both to use priorities, or replace all overlapping schedules including repeats.')
                warnings.extend(clock(x['start'])+'  '+x['title']+' · '+PRIORITIES[x.get('priority',1)] for x in clashes[:6])
            if warnings:
                warning,w=self.dialog('Recording conflict' if clashes else 'Review recording',545)
                buttons=add(box(False,8),button('Cancel',warning.close))
                if clashes:buttons.append(button('Replace schedules',lambda:(warning.close(),commit(True))))
                buttons.append(button('Keep both' if clashes else 'Schedule anyway',lambda:(warning.close(),commit()),'primary'))
                add(w,multiline('\n'.join(warnings)),buttons);warning.present()
            else:commit()
        add(p,label(title,'channel',True),label(clock(start)+' – '+clock(end),'live'),target,repeat,series,
            add(box(False,8),label('Minutes before','',True),before,label('After','',True),after),
            add(box(False,8),label('Priority','',True),priority),estimate,note,button('Schedule',save,'primary'))
        d.present()

    def recordings(self):
        d,p=self.dialog('Recordings',860,610)
        mode=Gtk.DropDown.new_from_strings(['Library','Unwatched','Watched','Schedule'])
        folder=label(str(self.rec_dir),'muted',True)
        items=box(True,8);status=label(self.space(),'live',True)
        def cancel(job):
            if job in self.jobs:
                self.cancel_schedule(job)
            draw()
        def protect(item):
            item['protected']=not item.get('protected')
            self.write('archive',self.archive);draw()
        def edit(item,delete=False):
            if delete and item.get('protected'):
                status.set_text('Unprotect this recording first.');return
            dialog,panel=self.dialog('Delete recording?' if delete else 'Rename recording',460)
            name=Gtk.Entry(text=item['title'])
            note=multiline('Delete this file permanently and remove its library entry?' if delete else 'Edit the library title.')
            def confirm():
                if item not in self.archive:return dialog.close()
                if delete:
                    try:Path(item['path']).unlink(missing_ok=True)
                    except OSError:note.set_text('Could not delete the file.');return
                    self.archive.remove(item)
                elif name.get_text().strip():item['title']=name.get_text().strip()
                else:return
                self.write('archive',self.archive);dialog.close();draw()
            add(panel,label(item['title'],'channel',True) if delete else name,note,
                add(box(False,10),button('Cancel',dialog.close),button('Delete' if delete else 'Save',confirm,'primary')))
            dialog.present()
        def reveal(path):
            try:Gio.AppInfo.launch_default_for_uri(path.parent.as_uri(),None)
            except GLib.Error:status.set_text('Cannot open folder')
        def draw(*_):
            clear(items);view=mode.get_selected()
            if view==3:
                for job in sorted(self.jobs,key=lambda j:j['start']):
                    detail=f"{PRIORITIES[job.get('priority',1)]}   ·   {clock(job['start'])} – {clock(job['end'])}   ·   {REPEATS[job['repeat']]}"
                    items.append(add(box(False,10),add(box(True,4),label(job['title'],'channel',True),
                        label(job['channel'],'live',True),label(detail,'muted',True)),button('Cancel schedule',lambda j=job:cancel(j))))
                if not self.jobs:items.append(multiline('Open a programme in the TV guide and choose Schedule recording.'))
                return
            for item in self.archive:
                if view and item['watched']!=(view==2):continue
                path=Path(item['path'])
                try:size=path.stat().st_size
                except OSError:size=0
                active=item['status'] in ('Recording','Finalising')
                status_text=item['status'] if size or active else 'Missing file'
                if size and status_text=='Partial':status_text='Partial · file retained'
                if size and status_text=='Saved' and (item.get('job') or {}).get('attempt'):status_text='Saved after retry'
                stamp=clock(item['start'])+'   ·   '+item['channel']
                info=f"{status_text}   ·   {duration(item['duration'])}   ·   {item['resolution']}   ·   {size/1048576:.1f} MiB"
                card=add(box(True,5),label(('✓  ' if item['watched'] else '')+item['title'],'channel',True),
                         label(stamp,'muted',True),label(info,'live',True))
                if 'timing_warnings' in item:
                    card.append(label(f"During capture   ·   {item['buffer_events']} buffer events   ·   {item['timing_warnings']} timing warnings",'muted',True))
                if item['description']:
                    desc=label(item['description'],'muted',True);desc.set_tooltip_text(item['description']);card.append(desc)
                if item.get('failure'):card.append(label(item['failure'],'muted',True))
                if not active:
                    play=button('Resume' if item['position'] else 'Play',lambda i=item:self.play_file(i),'primary')
                    play.set_sensitive(size>0)
                    card.append(add(box(False,6),play,button('Rename',lambda i=item:edit(i)),
                                    button('Open folder',lambda f=path:reveal(f)),button('Unprotect' if item.get('protected') else 'Protect',lambda i=item:protect(i)),button('Delete',lambda i=item:edit(i,True))))
                elif item['status']=='Recording':card.append(button('Stop recording',self.record_dialog))
                line=style(box(False,12,4),'recordcard')
                if item['art'] and self.prefs['logos']:line.append(self.logos.image(item['art'],item['title'],72))
                line.append(card);items.append(line)
            if not items.get_first_child():items.append(multiline('No recordings here yet. Choose ● Rec during playback or schedule a programme in the TV guide.'))
        mode.connect('notify::selected',draw)
        add(p,add(box(False,10),mode,status,button('Calendar & conflicts',self.calendar_dialog),button('Storage & series',self.storage_settings),button('Refresh',draw)),scroll(items),
            add(box(False,8),folder,button('Choose folder',lambda:self.choose_directory(folder)),button('Close',d.close)))
        draw();d.present()

    def play_file(self,item):
        path=Path(item['path'])
        if not path.is_file():return
        if self.local_window:return self.local_window.present()
        d,p=self.dialog(item['title'],900,610,size_key='Local recording')
        self.local_window=d
        self.player.set('mute','yes')
        status=label('Opening…','muted',True)
        local=Player(dict(self.prefs),status.set_text,None,None,None)
        seek=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,0,max(1,item['duration']),1)
        seek.set_draw_value(False);seek.set_hexpand(True)
        paused=False;loaded=False;done=False
        def load(*_):
            if not local.handle:return
            local.configure();local.set('cache','no');local.set('keep-open','yes')
            local.set('volume',self.prefs['volume']);local.set('mute','yes' if self.prefs['muted'] else 'no')
            local.set('start',item['position'])
            bridge.video_local(local.handle,bytes(path))
        local.area.connect('realize',load)
        def toggle():
            nonlocal paused
            paused=not paused;local.set('pause','yes' if paused else 'no')
            pause.set_label('Play' if paused else 'Pause')
        def seek_to(_,kind,pos):
            if local.handle:bridge.video_seek(local.handle,pos)
            return True
        seek.connect('change-value',seek_to)
        pause=button('Pause',toggle)
        def tick():
            nonlocal loaded
            if done or not local.handle:return False
            pos=local.get('time-pos');total=local.get('duration')
            self.local_active=bool(not paused and total>0 and pos>=0 and local.text('eof-reached')!='yes')
            self.sync_idle()
            if total>0:
                seek.set_range(0,total)
                if pos>=0:
                    loaded=True;seek.set_value(pos)
                    status.set_text(duration(pos)+' / '+duration(total))
                    item['watched']=pos>=total*.95 or local.text('eof-reached')=='yes'
                    item['position']=0 if item['watched'] else int(pos)
            elif local.text('idle-active')=='yes':status.set_text('Recording unavailable or incomplete')
            return True
        def closed(*_):
            nonlocal done
            tick();done=True;self.local_window=None
            self.local_active=False;self.sync_idle()
            if loaded:self.write('archive',self.archive)
            self.player.set('mute','yes' if self.prefs['muted'] or self.player.quiet else 'no')
            return False
        d.connect('close-request',closed)
        add(p,local.area,add(box(False,8),pause,seek,status,button('Close',d.close)))
        d.present();GLib.timeout_add(400,tick)
