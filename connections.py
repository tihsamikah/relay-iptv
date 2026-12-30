# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep network requests off the GTK thread and discard superseded checks."""
import time

from gi.repository import GLib, Gtk

from provider import Usage, fetch
from widgets import add, background, box, button, label, later


class Connections:
    def init_connections(self):
        self.account = ''
        self.meter = label('Provider', 'muted', True)
        self.sequence = 0
        self.samples = {}
        self.readings = {}
        self.switch_account()
        GLib.timeout_add_seconds(60, self.monitor)

    def switch_account(self):
        ref = self.player.ref if getattr(self,'playing',None) else self.scope or next(iter(self.enabled),'')
        if self.account != ref:
            self.account = ref
            self.monitor()

    def policy(self, ref):
        return {'limit': 1, 'delay': 2, 'strict': True} | self.read('policy/' + ref, {})

    def paint_meter(self):
        ref = self.account
        limit = self.policy(ref)['limit']
        usage = self.samples.get(ref, Usage())
        if not ref.startswith('xc:'):
            text = 'Local playback only'
            detail = 'M3U sources do not report other devices. Relay opens one stream at a time.'
        else:
            text = usage.display(limit)
            maximum = str(usage.maximum) if usage.maximum else 'unspecified'
            active = str(usage.active) if usage.active is not None else 'unknown'
            detail = f'Provider reports {active} active   ·   maximum {maximum}'
            if usage.denied:
                detail = 'The provider rejected this account.'
            if ref in self.readings:
                detail += time.strftime('   ·   %H:%M:%S', time.localtime(self.readings[ref]))
        self.meter.set_text(text)
        self.meter.set_tooltip_text(detail)

    def expiry_notice(self,ref,usage):
        item=getattr(self,'playlists',{}).get(ref,{})
        if not item.get('alerts',self.prefs['expiry_alerts']):return
        now=time.time()
        threshold=usage.reminder(now)
        if not threshold:return
        key='expiry/'+ref
        previous=self.read(key,[])
        if previous and previous[0]==usage.expires and previous[1]<=threshold:return
        self.write(key,[usage.expires,threshold])
        self.announce(item.get('name','Relay IPTV')+' subscription',usage.subscription(now))

    def monitor(self):
        self.paint_meter()
        for key in self.enabled:
            if key.startswith('xc:'):self.check_usage(key)
        return True

    def check_usage(self, ref, callback=None, valid=lambda: True):
        self.sequence += 1
        seq = self.sequence

        def finish(usage):
            if not valid():
                return
            if not hasattr(self,'last_sample'):self.last_sample={}
            if seq>=self.last_sample.get(ref,0):
                self.last_sample[ref]=seq
                self.samples[ref] = usage
                self.readings[ref] = time.time()
                if ref == self.account:
                    self.paint_meter()
                if ref in self.enabled:self.expiry_notice(ref,usage)
                if self.provider_cards:self.paint_cards()
            if callback:
                callback(usage)

        def run():
            later(finish, fetch(ref))
        background(run)

    def before_stream(self, ref, released, valid, proceed, blocked):
        """Wait for release and check account usage while the tune request remains valid."""
        # A previous Relay connection may remain counted briefly after curl exits.
        policy = self.policy(ref)
        wait = max(0, released + policy['delay'] - time.monotonic()) if released else 0

        def decide(usage, retry):
            if not valid():return
            current = self.policy(ref)
            reason = usage.reason(current['limit'], current['strict'])
            if reason and retry and usage.active and not usage.denied:
                self.detail.set_text('Waiting for the previous connection to clear…')
                GLib.timeout_add(2000, check, False)
            elif reason:
                blocked(reason)
            else:
                proceed()

        def check(retry):
            if not valid():
                return False
            if ref.startswith('xc:'):
                self.detail.set_text('Checking provider connections…')
                self.check_usage(ref, lambda usage: decide(usage, retry), valid)
            else:
                proceed()
            return False

        recent = released > 0 and time.monotonic() - released < 15
        if wait:
            self.detail.set_text('Releasing the previous connection…')
            GLib.timeout_add(int(wait * 1000) + 1, check, recent)
        else:
            check(recent)

    def connection_settings(self,ref):
        policy=self.policy(ref)
        xc=ref.startswith('xc:')
        d,panel=self.dialog('Connection limits',520)
        panel.append(label(self.playlists[ref]['name'],'channel',True))
        limit = Gtk.SpinButton.new_with_range(1, 999, 1)
        limit.set_value(policy['limit'])
        limit.set_sensitive(xc)
        delay = Gtk.SpinButton.new_with_range(0, 30, 1)
        delay.set_value(policy['delay'])
        strict = Gtk.Switch(active=policy['strict'], sensitive=xc)
        add(panel, add(box(False, 12), label('Maximum concurrent streams', '', True), limit),
            label('The lower of your setting and the reported limit applies.', 'muted'),
            add(box(False, 12), label('Release delay in seconds', '', True), delay),
            add(box(False, 12), label('Block when usage is unknown', '', True), strict),
            label('Counts include other devices and may be delayed.', 'muted'))

        def save():
            self.write('policy/' + ref, dict(limit=limit.get_value_as_int(),
                                              delay=delay.get_value_as_int(),
                                              strict=strict.get_active()))
            self.paint_meter()
            d.close()


        panel.append(add(box(False, 8), label('', '', True), button('Cancel', d.close),
                         button('Save', save, 'primary')))
        self.monitor()
        d.present()
