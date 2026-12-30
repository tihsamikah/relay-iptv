# SPDX-License-Identifier: GPL-3.0-or-later
"""Xtream account counters and single-player connection policy."""
import hashlib
import math
import time
import json
import urllib.request
from dataclasses import dataclass

import xtream


def identity(source):
    if source.startswith('xc:'):
        return source
    return 'playlist:' + hashlib.sha256(source.encode()).hexdigest()


def counter(value):
    if isinstance(value, (str, int)) and str(value).isascii() and str(value).isdigit():
        return int(value)
    return None


@dataclass(frozen=True)
class Usage:
    active: int | None = None
    maximum: int | None = None
    denied: bool = False
    status: str = 'Unknown'
    expires: int | None = None

    def days(self,now):
        if not self.expires:return None
        return max(0,math.ceil((self.expires-now)/86400))

    def reminder(self,now):
        days=self.days(now)
        if not days or self.denied:return None
        return next((n for n in (1,7,14,30) if days<=n),None)

    def subscription(self,now):
        if not self.expires:return self.status+'   ·   Expiry unavailable'
        date=time.strftime('%d %b %Y',time.localtime(self.expires))
        days=self.days(now)
        if not days:return 'Expired   ·   '+date
        return f'{self.status}   ·   Expires {date}   ·   {days} day{"s" if days!=1 else ""} left'


    @classmethod
    def parse(cls, payload):
        info = payload.get('user_info') or {}
        denied = str(info.get('auth')) == '0' or str(info.get('status')).lower() in {
            'disabled', 'banned', 'expired', 'inactive'
        }
        status=str(info.get('status')).capitalize()
        if status not in ('Active','Expired','Disabled','Inactive','Banned','Trial'):
            status='Rejected' if denied else 'Unknown'
        expires=counter(info.get('exp_date'))
        if not expires or expires>253402300799:expires=None
        return cls(counter(info.get('active_cons')), counter(info.get('max_connections')), denied,status,expires)

    def effective(self, limit):
        return min(limit, self.maximum) if self.maximum else limit

    def reason(self, limit, strict):
        if self.denied:
            return 'Provider rejected the account. Check Sources.'
        if self.active is None:
            if strict:
                return 'Usage unavailable. Check Settings → Providers.'
        elif self.active >= self.effective(limit):
            return f'Limit reached ({self.active}/{self.effective(limit)}). Stop the other stream and retry.'
        return None

    def display(self, limit):
        if self.denied:
            return 'Account unavailable'
        if self.active is None:
            return f'Usage unknown  ·  limit {limit}'
        return f'{self.active} / {self.effective(limit)} streams in use'


def fetch(ref):
    try:
        login = xtream.lookup(ref)
        url = xtream.endpoint(login, account_info=True)
        req = urllib.request.Request(url, headers={'User-Agent': 'Relay/0.3'})
        with urllib.request.urlopen(req, timeout=7) as response:
            return Usage.parse(json.loads(response.read(1024 * 1024)))
    except Exception:
        # URLs and transport exceptions can contain login details.
        return Usage()
