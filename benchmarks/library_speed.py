# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with PYTHONPATH=. python benchmarks/library_speed.py in a fresh process."""
import os
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter


def benchmark():
    import catalog
    import library

    state=library.settings()
    feeds=[]
    path=library.ROOT/'synthetic.m3u'
    print('Channels   Import (s)   All (ms)   Group (ms)   Search (ms)')
    try:
        for size in (50000,100000,250000,500000):
            with path.open('w') as playlist:
                playlist.write('#EXTM3U\n')
                for i in range(size):
                    playlist.write(f'#EXTINF:-1 group-title="Group {i%250}",Channel {i:06d}\nhttp://example.invalid/{i}.ts\n')
            start=perf_counter()
            catalog.refresh(state,feeds,[('channels',str(path))],None,lambda _:None)
            elapsed=perf_counter()-start
            timings=[]
            for mode,group,term,total in [('All channels',None,'',size),('Group','Group 13','',size//250),
                                          ('All channels',None,'01234',sum('01234' in f'{i:06d}' for i in range(size)))]:
                samples=[]
                for _ in range(3):
                    start=perf_counter()
                    rows,count,_,_=library.query(mode,group,term,0,lambda:True)
                    samples.append((perf_counter()-start)*1000)
                    assert count==total and rows,(count,total)
                timings.append(round(median(samples),2))
            print(size,round(elapsed,2),*timings,sep='\t',flush=True)
    finally:
        state.close()


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:
        os.environ['XDG_DATA_HOME']=folder
        benchmark()
