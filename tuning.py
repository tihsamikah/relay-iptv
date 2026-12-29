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
