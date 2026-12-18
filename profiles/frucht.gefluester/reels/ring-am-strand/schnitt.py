"""Erstellt die beiden 30-Sekunden-Dateien mit eingebrannten deutschen Untertiteln."""
from pathlib import Path
import subprocess as sp
import os
os.chdir(Path(__file__).parent)
def timecode(t):
    return f'0:00:{t:05.2f}'
def subtitle_file(part):
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Wort,Inter Display Black,86,&H00FFFFFF,&H002DDFFF,&H00250E27,&H750E0412,1,0,0,0,100,100,0,0,1,6.6,4,5,0,0,0,1
Style: Kopf,Inter Black,39,&H00FFFFFF,&H002DDFFF,&H00250E27,&H80250E27,1,0,0,0,100,100,1.3,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events=[]
    def line(start,end,msg,style="Wort",layer=1):
        events.append(f'Dialogue: {layer},{timecode(start)},{timecode(end)},{style},,0,0,0,,{msg}')
    def pill(x,y,w,h,r,color,start,end):
        d=f'm {r} 0 l {w-r} 0 b {w} 0 {w} {r//2} {w} {r} l {w} {h-r} b {w} {h} {w-r//2} {h} {w-r} {h} l {r} {h} b 0 {h} 0 {h-r//2} 0 {h-r} l 0 {r} b 0 0 {r//2} 0 {r} 0'
        line(start,end,r'{\an7\pos('+f'{x},{y}'+r')\fad(0,170)\p1\1c&H'+color+'&}'+d,'Kopf',0)
    # Number each part within TikTok's central safe area.
    pill(72,198,408,72,35,'40122F',0,3.8)
    pill(491,198,186,72,35,'2EDFFF',0,3.8)
    line(0,3.8,r'{\pos(276,234)\fad(0,170)}FRUCHTGEFLÜSTER','Kopf')
    line(0,3.8,r'{\pos(584,234)\fad(0,170)\1c&H40122F&}TEIL '+str(part)+'/2','Kopf')
    def word(from_,to_,msg,y=1320,size=86):
        msg=msg.replace('|',r'\N').replace('*',r'{\c&H2DE6FF&}').replace('~',r'{\c&HFFFFFF&}')
        effect=r'{\pos(506,'+str(y)+r')\fs'+str(size)+r'\fscx92\fscy92\t(0,85,\fscx100\fscy100)\fad(30,75)}'
        line(from_,to_,effect+msg)
    if part==1:
        word(.68,2.95,'Stella, willst du|*mich heiraten?',461)
        word(6.11,7.12,'*Hey!',436,103)
        word(7.16,8.94,'Bleib *sofort~ stehen!',439,79)
        word(8.99,11.50,'Gib mir *meinen|Ring~ zurück!',445)
        word(12.74,13.97,'*Deinen?',1320,104)
        word(14.03,16.79,'Dann frag mal die|*Braut~ da drüben!',1385)
        word(18.16,19.34,'*Bruno!',1320,98)
        word(19.37,20.91,'Wo bleibst du denn?',1320,77)
        word(20.99,23.72,'Wir heiraten in|*fünf Minuten!',1410)
        word(24.67,25.90,'*Bruno?',1320,97)
        word(25.93,27.04,'Du wolltest doch',1320,83)
        word(27.04,28.68,'gerade *mich~|heiraten!',1320,92)
        word(28.71,30,'*Weiter in Teil 2',1320,83)
    else:
        word(.38,1.90,'*Moment mal!',1320,95)
        word(1.95,3.46,'Du hast *uns beiden',1320,80)
        word(3.46,5.51,'einen *Antrag~|gemacht?',1412,87)
        word(6.06,7.96,'Euch *beiden?',1320,95)
        word(8.18,11.17,'Mädels, *dreht~|euch mal *um!')
        word(14.27,15.77,'*BRUNO!',1320,109)
        word(15.80,17.64,'WIR *WARTEN!',1320,97)
        word(18.45,20.37,'Die Hochzeit|*fällt aus!')
        word(20.39,22.04,'Die *Party~ bleibt!',1300,91)
        word(24.97,26.61,'Ich muss für *zwölf',1320,81)
        word(26.61,28.31,'*Hochzeiten~|abwaschen?',1395,85)
        word(28.36,30,'*Gerechte Strafe?',612,86)
    Path(f'teil-{part}.ass').write_text(head+'\n'.join(events)+'\n')

def render(part):
    subtitle_file(part)
    args=['ffmpeg','-nostdin','-v','error','-y','-filter_complex_threads','3']
    filters=[]
    for i in range(5):
        args+=['-threads','1','-i',f'szenen/{5*(part-1)+i+1:02d}.mp4']
        filters.append(f'[{i}:v]trim=end_frame=144,setpts=PTS-STARTPTS[v{i}]')
    args+=['-i',f'ton/mix-{part}.wav']
    filters.append(''.join(f'[v{i}]' for i in range(5))+f'concat=n=5:v=1:a=0,scale=1080:1964:flags=lanczos,crop=1080:1920,setsar=1,ass=teil-{part}.ass,format=yuv420p[out]')
    args+=['-filter_complex',';'.join(filters),'-map','[out]','-map','5:a','-c:v','libx264','-preset','fast','-threads','6','-crf','18','-r','24','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-c:a','aac','-b:a','192k','-movflags','+faststart','-map_metadata','-1','-t','30',f'teil-{part}.mp4']
    sp.run(args,check=True)
if __name__=="__main__":
    for part in (1,2): render(part)
