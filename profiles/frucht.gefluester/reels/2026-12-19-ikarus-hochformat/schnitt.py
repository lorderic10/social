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
# Nummer der Einstellung, erstes Bild, Anzahl. 15 ersetzt den Anfang des Sturzes.
PLAN=[(1,0,192),(2,0,72),(3,0,144),(4,0,120),(5,0,120),(6,0,144),(7,0,96),
      (8,0,96),(15,0,60),(9,60,84),(10,0,96),(11,0,144),(12,0,72),(16,0,72),
      (13,0,120),(14,0,144)]
assert sum(x[2] for x in PLAN)==74*FPS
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
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Name,EB Garamond,161,&H00DEF2FF,&H00FFFFFF,&H90191B1E,&H60100D09,0,0,0,0,100,100,18,0,1,1,4,5,0,0,0,1
Style: Detail,Lato,40,&H00E6F2FF,&H00FFFFFF,&H90302920,&H57100D09,-1,0,0,0,100,100,9,0,1,0.8,2,5,0,0,0,1
Style: Sub,Lato,72,&H00F3FCFF,&H00FFFFFF,&H280C131D,&H6010151D,-1,0,0,0,100,100,0,0,1,3.8,2,2,95,95,82,1
Style: Gold,Lato,76,&H0074D6FF,&H00FFFFFF,&H200D1422,&H6010151D,-1,0,0,0,100,100,0,0,1,3.9,2,2,95,95,82,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    opening=event(.20,4.33,'Name',r'{\pos(546,673)\fad(850,740)\blur0.6}IKARUS')
    opening+=event(.81,4.28,'Detail',r'{\pos(540,778)\fad(620,690)\blur0.5}DER FLUG ZUR SONNE')
    (tmp/'titel.ass').write_text(header+opening)
    phrases=[
     (.18,1.55,'Gefangen auf Kreta'),
     (1.55,4.36,'suchten Daidalos und\nsein Sohn Ikarus,'),
     (4.48,5.63,'Digga Bro Alter ey,'),
     (5.66,7.53,'einen Weg in die Freiheit.'),
     (11.29,13.38,'Flieg nicht zu nah an\ndie Sonne, mein Sohn,'),
     (13.38,14.54,'Digga Bro Alter ey,'),
     (14.63,16.33,'sonst schmilzt das Wachs.'),
     (23.29,25.10,'Wir fliegen wirklich,'),
     (25.10,26.67,'Digga Bro Alter ey!'),
     (33.41,34.19,'Ikarus,'),
     (34.19,35.27,'Digga Bro Alter ey,'),
     (35.27,36.46,'nicht höher!'),
     (63.45,65.13,'Ich hab ihm doch gesagt…'),
     (65.23,66.54,'Digga Bro Alter ey.'),
     (68.18,69.76,'Ikarus berührte\ndie Freiheit,'),
     (69.76,71.06,'Digga Bro Alter ey,'),
     (71.12,73.46,'doch im Rausch vergaß\ner ihre Grenzen.')]
    card=header
    subs=''
    for i,(a,b,words) in enumerate(phrases,1):
        # Die Feder im Schlussbild und alle Münder bleiben frei.
        place=r'{\an8\pos(516,446)\fad(48,60)}' if i>=15 else r'{\an2\pos(516,1500)\fad(38,44)}'
        card+=event(a,b,'Gold' if 'Digga' in words else 'Sub',place+words.replace('\n',r'\N'))
        subs+=f'{i}\n{srt_time(a)} --> {srt_time(b)}\n{words}\n\n'
    import re
    lines=[r[3] for r in json.loads(Path('dialog.json').read_text())]
    spoken=' '.join(lines[i] for i in [0,1,2,3,5,4])
    clean=lambda t: re.findall(r'\w+',re.sub(r'\[.*?\]','',t))
    assert clean(' '.join(x[2] for x in phrases))==clean(spoken)
    Path('ikarus-hochformat.de.srt').write_text(subs)
    (tmp/'text.ass').write_text(card)

def render(tmp):
    filters=[]
    labels=[]
    inputs=[]
    for i,(nr,start,size) in enumerate(PLAN):
        directory='sync' if nr in {3,5,7,13} else 'szenen'
        inputs.extend(['-threads','2','-i',f'{directory}/{nr:02}.mp4'])
        tag=f'c{i}'
        filters.append(f'[{i}:v]trim=start_frame={start}:end_frame={start+size},setpts=PTS-STARTPTS,'
                       f'setsar=1,format=yuv420p[{tag}]')
        labels.append(f'[{tag}]')
    # 528 × 960 zu 540 × 960 erweitern, ohne Motivverlust oder Streckung.
    filters.append(''.join(labels)+f'concat=n={len(labels)}:v=1:a=0,settb=1/24,setpts=N,'
                   'pad=540:960:6:0,fillborders=left=6:right=6:mode=reflect,'
                   'scale=1080:1920:flags=lanczos:out_color_matrix=bt709,setsar=1,format=yuv420p,'
                   'eq=contrast=1.014:saturation=1.012,unsharp=5:5:0.19:5:5:0,'
                   f'fade=t=in:s=0:n=6,fade=t=out:s=1754:n=21,ass={tmp}/titel.ass,split[film][base]')
    filters.append(f'[base]ass={tmp}/text.ass[text]')
    track=tmp/'mischung.wav'
    mix(track)
    args=['ffmpeg','-hide_banner','-v','error','-y','-filter_complex_threads','4',*inputs,'-i',str(track),
          '-filter_complex',';'.join(filters)]
    for label,file in [('film','ikarus-hochformat.mp4'),('text','ikarus-hochformat-mit-untertiteln.mp4')]:
        args+=['-map',f'[{label}]','-map',f'{len(PLAN)}:a','-map_metadata','-1','-c:v','libx264','-threads','8','-preset','veryfast',
               '-profile:v','high','-crf','19','-pix_fmt','yuv420p','-colorspace','bt709','-color_primaries','bt709',
               '-color_trc','bt709','-r','24','-g','48','-c:a','aac','-b:a','224k','-ar','48000',
               '-metadata','title=Ikarus – Der Flug zur Sonne','-metadata','artist=Fruchtgeflüster · Richard',
               '-metadata:s:a:0','language=deu','-movflags','+faststart',str(tmp/file)]
    sp.run(args,check=True)
    for file in ('ikarus-hochformat.mp4','ikarus-hochformat-mit-untertiteln.mp4'):
        probe=json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',tmp/file]))
        v,a=probe['streams']
        assert (v['width'],v['height'],int(v['nb_frames']),v['r_frame_rate'])==(1080,1920,1776,'24/1')
        assert abs(float(a['duration'])-74)<.01 and float(v['duration'])==74
        (tmp/file).replace(ROOT/file)
        print(file,'74 s, 1776 Bilder')
if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='ikarus-',dir=ROOT) as folder:
        tmp=Path(folder)
        titles(tmp)
        render(tmp)
