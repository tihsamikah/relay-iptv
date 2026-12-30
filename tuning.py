# SPDX-License-Identifier: GPL-3.0-or-later
"""Playback profiles. Integer choices are also the portable backup schema."""
CHOICES = {
    'decoder': ('Decoder', ['Automatic', 'NVDEC', 'Software']),
    'deint': ('Deinterlacing', ['Automatic', 'Always', 'Disabled']),
    'sync': ('Video sync', ['Audio', 'Display resample', 'Display drop']),
    'aspect': ('Aspect ratio', ['Original', '16∶9', '4∶3', 'Zoom to fill']),
}
LIMITS = {'audio_ms': (-5000,5000), 'switch_ms': (0,2000),
          **{key:(0,len(values)-1) for key,(_,values) in CHOICES.items()}}
PROFILES = {
    'Balanced': dict(buffer=10,adaptive=False,decoder=0,deint=0,sync=0,aspect=0,audio_ms=0),
}
PROFILES['Maximum stability'] = dict(PROFILES['Balanced'],buffer=30,adaptive=True)
PROFILES['Low latency'] = dict(PROFILES['Balanced'],buffer=2)
DEFAULTS = dict(PROFILES['Balanced'],switch_ms=200,confirm_stop=False,expiry_alerts=False)


def playback_options(p):
    return {'hwdec': ('auto-safe','nvdec','no')[p['decoder']],
            'deinterlace': ('auto','yes','no')[p['deint']],
            'video-sync': ('audio','display-resample','display-vdrop')[p['sync']],
            'video-aspect-override': ('no','16:9','4:3','no')[p['aspect']],
            'panscan': int(p['aspect']==3), 'audio-delay': p['audio_ms']/1000}


def migrate(options):
    if 'decoder' not in options and not options.get('hardware',True):
        options['decoder']=2
    return options

WINDOWS=(0,5,15,30,60)
BUDGETS=(256,512,1024,2048,4096,8192)
LIMITS.update(window=(0,4),ram=(0,5),theme=(0,2),accent=(0,3),scale=(80,130),
              lead=(1,60),sort=(0,3))
DEFAULTS.update(window=1,ram=2,theme=0,accent=0,scale=100,lead=5,sort=0,
                pin=False,disk_logos=False,show_restart=True,show_info=True,
                show_mini=True,show_volume=True,show_seek=True)

LIMITS.update(pad_before=(0,60),pad_after=(0,60),back=(5,300),forward=(5,300),
              hud_seconds=(1,30),detect_seconds=(5,180))
DEFAULTS.update(pad_before=0,pad_after=0,back=30,forward=30,hud_seconds=5,
                detect_seconds=30,black=False,freeze=False,audio_loss=False,
                tray=True,hide_close=False,only_favourites=False,large_hud=True)

LIMITS.update(guide_days=(0,365),rank_by=(0,6),quota=(0,100000),warn_gb=(0,500),
              keep_days=(1,3650),backup_hours=(0,720),backup_keep=(1,365))
DEFAULTS.update(guide_days=0,rank_by=6,quota=0,warn_gb=2,keep_days=30,
                backup_hours=0,backup_keep=10,nav_recent=True,nav_fav=True,
                nav_sources=True,nav_tools=True,include_logos=False)
LIMITS.update(rec_retries=(0,5),rec_delay=(5,300))
DEFAULTS.update(rec_retries=1,rec_delay=15)

DEFAULTS.update(smooth=False,transition=1,fade_ms=350,stall_ms=500,fade_sound=False,
                stall_note=True,smart_order=False,banner=True,banner_seconds=4,
                guide_opacity=85,bottom_guide=False,media_keys=False)
LIMITS.update(transition=(0,2),fade_ms=(100,1000),stall_ms=(250,5000),
              banner_seconds=(1,15),guide_opacity=(50,100))
