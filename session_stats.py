# SPDX-License-Identifier: GPL-3.0-or-later
"""Constant-space, monotonic playback measurements. No channel identifiers."""
import re


def languages(value):
    parts=[x.strip().lower() for x in value.split(',') if x.strip()]
    if len(parts)>8 or any(not re.fullmatch('[a-z]{2,3}(-[a-z0-9]{2,8})?',x) for x in parts):
        raise ValueError('Use comma-separated language codes such as eng, fra or en-GB.')
    return ','.join(dict.fromkeys(parts))


def track_options(defaults,override):
    enabled=defaults.get('enabled',False) if override is None else override
    return {'alang':defaults.get('audio',''),'slang':defaults.get('sub',''),
            'sub-visibility':'yes' if enabled else 'no','sid':'auto' if enabled else 'no'}


def failure_reason(net,http,reason):
    if net==22:
        return {401:'HTTP 401 · Check provider credentials',403:'HTTP 403 · Provider denied access',
                404:'HTTP 404 · Stream unavailable',429:'HTTP 429 · Too many requests'}.get(http,'Provider returned an HTTP error')
    if net==28:return 'Network timeout · Provider did not respond in time'
    if net==6:return 'Provider address could not be resolved'
    if net==7:return 'Could not connect to provider'
    if reason=='Decoder error':return 'Decoder error · Try Software under Playback'
    return reason


class Session:
    """Accumulate one tune in constant space. Start counting at the first playing sample."""
    def __init__(self):
        self.previous=None
        self.active=self.buffering=self.run=self.longest=0
        self.incidents=self.samples=self.bits=0
        self.warnings=0

    def sample(self,now,state,bitrate):
        """Account for the interval ending at now in monotonic seconds. Bitrate is in bits per second."""
        if self.previous is None and state!='Playing':return
        elapsed=0 if self.previous is None else max(0,now-self.previous)
        self.previous=now
        if state=='Paused':
            self.run=0
            return
        self.active+=elapsed
        if state!='Playing':
            if not self.run and elapsed:self.incidents+=1
            self.run+=elapsed
            self.buffering+=elapsed
            self.longest=max(self.longest,self.run)
        else:
            self.run=0
            if bitrate>0:
                self.samples+=1
                self.bits+=bitrate

    def values(self):
        h,remain=divmod(int(self.active),3600)
        m,s=divmod(remain,60)
        return [f'{h}:{m:02}:{s:02}',f'{100*(1-self.buffering/self.active):.2f}%' if self.active else '—',
                str(self.incidents),f'{self.buffering:.1f} s',f'{self.longest:.1f} s',str(self.warnings),
                f'{self.bits/self.samples/1e6:.2f} Mb/s' if self.samples else '—']
