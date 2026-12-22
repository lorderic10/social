"""Lokaler Filmschnitt mit FFmpeg, libass, Lato, EB Garamond und NumPy. Kein API-Aufruf."""
from pathlib import Path
import json
import os
import subprocess as sp
import tempfile
from mischung import mix

ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
FPS=24
DURATIONS=[r['duration'] for r in json.loads(Path('vidu.json').read_text())]
assert sum(DURATIONS)==60
def ass_time(t):
    cs=round(t*100)
    return '0:%02d:%02d.%02d'%(cs//6000,cs//100%60,cs%100)
def srt_time(t):
    ms=round(t*1000)
    return '00:%02d:%02d,%03d'%(ms//60000,ms//1000%60,ms%1000)
def event(a,b,style,line):
    return f'Dialogue: 0,{ass_time(a)},{ass_time(b)},{style},,0,0,0,,{line}\n'
def titles(tmp):
    header="""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Name,EB Garamond,161,&H00DEF2FF,&H00FFFFFF,&H90191B1E,&H60100D09,0,0,0,0,100,100,18,0,1,1,4,5,0,0,0,1
Style: Detail,Lato,40,&H00E6F2FF,&H00FFFFFF,&H90302920,&H57100D09,-1,0,0,0,100,100,9,0,1,0.8,2,5,0,0,0,1
Style: Sub,Lato,67,&H00F3FCFF,&H00FFFFFF,&H280C131D,&H6010151D,-1,0,0,0,100,100,0,0,1,3.8,2,2,95,95,82,1
Style: Gold,Lato,68,&H0074D6FF,&H00FFFFFF,&H200D1422,&H6010151D,-1,0,0,0,100,100,0,0,1,3.9,2,2,95,95,82,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    opening=event(.20,4.78,'Name',r'{\pos(512,475)\fad(850,740)\blur0.6}IKARUS')
    opening+=event(.81,4.72,'Detail',r'{\pos(506,576)\fad(620,690)\blur0.5}DER FLUG ZUR SONNE')
    (tmp/'titel.ass').write_text(header+opening)
    phrases=[
     (.18,1.55,'Gefangen auf Kreta'),
     (1.55,4.36,'suchten Daidalos und sein Sohn Ikarus,'),
     (4.52,6.03,'Digga Bro Alter ey,'),
     (6.03,7.88,'einen Weg in die Freiheit.'),
     (11.32,13.43,'Flieg nicht zu nah an die Sonne, mein Sohn,'),
     (13.43,15.20,'Digga Bro Alter ey,'),
     (15.27,16.91,'sonst schmilzt das Wachs.'),
     (23.19,25.01,'Wir fliegen wirklich,'),
     (25.01,26.94,'Digga Bro Alter ey!'),
     (33.99,34.80,'Ikarus,'),
     (34.80,36.35,'Digga Bro Alter ey,'),
     (36.35,37.34,'nicht höher!'),
     (52.67,54.29,'Ikarus berührte die Freiheit,'),
     (54.29,56.04,'Digga Bro Alter ey,'),
     (56.08,58.56,'doch im Rausch vergaß er ihre Grenzen.')]
    card=header
    subs=''
    for i,(a,b,words) in enumerate(phrases,1):
        # Den letzten Satz über der Feder positionieren.
        place=r'{\an8\pos(960,96)\fad(55,75)}' if i==15 else r'{\fad(45,55)}'
        card+=event(a,b,'Gold' if 'Digga' in words else 'Sub',place+words)
        subs+=f'{i}\n{srt_time(a)} --> {srt_time(b)}\n{words}\n\n'
    spoken=' '.join(r[3].split('] ',1)[1] for r in json.loads(Path('dialog.json').read_text()))
    assert ' '.join(x[2] for x in phrases)==spoken
    Path('ikarus.de.srt').write_text(subs)
    (tmp/'text.ass').write_text(card)

def render(tmp):
    filters=[]
    labels=[]
    inputs=[]
    for i,secs in enumerate(DURATIONS):
        inputs.extend(['-threads','2','-i','szenen/%02d.mp4'%(i+1)])
        # Ab Bild 119 auf Ikarus' Blickachse schneiden, das Flügelgestell links ausblenden.
        pieces=[(0,119,'938:528:10:0'),(119,192,'800:450:130:10')] if not i else [(0,FPS*secs,'938:528:10:0')]
        for a,b,detail in pieces:
            tag='c%d'%len(labels)
            grade='eq=contrast=1.018:saturation=1.018'
            filters.append(f'[{i}:v]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,crop={detail},'
                           f'scale=1920:1080:flags=lanczos:out_color_matrix=bt709,setsar=1,format=yuv420p,'
                           f'{grade},unsharp=5:5:0.23:5:5:0[{tag}]')
            labels.append(f'[{tag}]')
    filters.append(''.join(labels)+f'concat=n={len(labels)}:v=1:a=0,settb=1/24,setpts=N,'
                   f'fade=t=in:s=0:n=6,fade=t=out:s=1414:n=25,ass={tmp}/titel.ass,split[film][base]')
    filters.append(f'[base]ass={tmp}/text.ass[text]')
    track=tmp/'mischung.wav'
    mix(track)
    args=['ffmpeg','-hide_banner','-v','error','-y','-filter_complex_threads','4',*inputs,'-i',str(track),
          '-filter_complex',';'.join(filters)]
    for label,file in [('film','ikarus.mp4'),('text','ikarus-mit-untertiteln.mp4')]:
        args+=['-map',f'[{label}]','-map','10:a','-map_metadata','-1','-c:v','libx264','-threads','8','-preset','fast',
               '-profile:v','high','-crf','17','-pix_fmt','yuv420p','-colorspace','bt709','-color_primaries','bt709',
               '-color_trc','bt709','-r','24','-g','48','-c:a','aac','-b:a','224k','-ar','48000',
               '-metadata','title=Ikarus – Der Flug zur Sonne','-metadata','artist=Fruchtgeflüster · Richard',
               '-metadata:s:a:0','language=deu','-movflags','+faststart',str(tmp/file)]
    sp.run(args,check=True)
    for file in ('ikarus.mp4','ikarus-mit-untertiteln.mp4'):
        probe=json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',tmp/file]))
        v,a=probe['streams']
        assert (v['width'],v['height'],int(v['nb_frames']),v['r_frame_rate'])==(1920,1080,1440,'24/1')
        assert abs(float(a['duration'])-60)<.01 and float(v['duration'])==60
        (tmp/file).replace(ROOT/file)
        print(file,'60 s, 1440 Bilder')
if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='ikarus-',dir=ROOT) as folder:
        tmp=Path(folder)
        titles(tmp)
        render(tmp)
