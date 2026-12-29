"""Xtream account counters and single-player connection policy."""
import hashlib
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

    @classmethod
    def parse(cls, payload):
        info = payload.get('user_info') or {}
        denied = str(info.get('auth')) == '0' or str(info.get('status')).lower() in {
            'disabled', 'banned', 'expired', 'inactive'
        }
        return cls(counter(info.get('active_cons')), counter(info.get('max_connections')), denied)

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
