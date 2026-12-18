"""Original score for 'Der geklaute Ring'. Run with Python 3 and NumPy."""
import wave
from pathlib import Path
import numpy as np

SR = 48000
N = SR * 30
BEAT = 0.5
TAU = np.pi * 2
out_dir = Path(__file__).parent

# Bass and four strings from low to high. Adjacent voicings share open notes.
chords = {
    "F6":  (41, 57, 60, 62, 65), "F": (41, 57, 60, 65, 69),
    "Am":  (45, 57, 60, 64, 67), "Bb": (34, 58, 62, 65, 69),
    "Bbm": (34, 58, 61, 65, 68), "Gm": (43, 58, 62, 65, 67),
    "C":   (36, 58, 60, 64, 67), "C9": (36, 58, 62, 64, 67),
    "Dm":  (38, 57, 60, 62, 65), "A": (33, 57, 61, 64, 67),
    "Eo":  (40, 58, 61, 64, 67), "As": (33, 57, 62, 64, 67),
    "Eb":  (39, 58, 62, 63, 67), "D": (38, 57, 60, 62, 66),
    "G":   (43, 59, 62, 65, 69), "C+": (36, 58, 60, 64, 68),
}

def env(t, rise, decay):
    return -np.expm1(-t/rise)*np.exp(-t/decay)

def hz(n):
    return 440 * 2**((n-69)/12)

def sine(cycles):
    return np.sin(cycles*TAU)

def noise(t, spread=6):
    x = rng.standard_normal(t.size)
    if spread == 1:
        return x
    w = np.hanning(2*spread+1)
    return np.convolve(x, w / np.linalg.norm(w), mode="same")

def put(b, x, gain, pan=0, human=0.003):
    i = max(0, round(SR*(b*BEAT + rng.normal(0,human))))
    n = min(len(x), N-i)
    if n < 2:
        return
    sig = x[:n]*gain
    sig[-min(256,n):] *= np.linspace(1,0,min(256,n))
    # Square-root panning, keeping the lowest instruments near the centre.
    mix[i:i+n] += sig[:,None] * np.sqrt([1-pan,1+pan])

def times(d):
    return np.arange(round(SR*d))/SR

def mallet(b, note, vol=1, pan=.12, sustain=1):
    f = hz(note + rng.normal(0,.026))
    t = times(1.8*sustain)
    a = .215*sustain * (460/f)**.22
    # Tuned rosewood bars. Fast higher modes damp away before the root.
    x = sine(f*t + .014*np.sin(t*37))*env(t,.0024,a)
    x += .24*sine(4.01*f*t+.22)*env(t,.0009,.040)
    x += .11*sine(9.8*f*t+.21)*env(t,.0008,.020)
    x += .055*noise(t,12)*env(t,.00065,.012)
    x += .155*sine(f*t*2.002)*env(t,.0018,a*.54)
    put(b,x,vol*.18,pan+rng.uniform(-.10,.10))

def uke(b,note,vol,pan,d):
    t = times(d+.046)
    f = hz(note+rng.normal(0,.045))
    x = np.zeros_like(t)
    position = rng.uniform(.16,.29)
    for k in range(1,11):
        freq = f*k*(1+.000064*k*k)
        cycle = freq*t + .00040*freq*(-np.expm1(-42*t))
        x += (np.sin(k*position*np.pi)/k**1.25)*sine(cycle)*env(t,.0016,.50/(1+.24*k))
    x += .049*noise(t,8)*env(t,.00045,.008)
    x *= np.clip((d+.046-t)/.046,0,1)
    put(b,x,vol*.076,pan)

def brush(b, ch, v, duration, direction=1):
    notes = chords[ch][1:][::direction]
    for j,n in enumerate(notes):
        uke(b+.019*j,n,v*rng.uniform(.78,1.10),-.38+.052*j,duration)
    t = times(.09)
    put(b,noise(t,4)*env(t,.012,.014),.018*v,-.44)

def bass(b,note,v=1,d=.5):
    t = times(d+.070)
    cycle=hz(note)*(t+.00034*(-np.expm1(-72*t)))
    x = sine(cycle)*env(t,.006,.42) + .42*sine(cycle*2)*env(t,.003,.23)
    x += .21*sine(cycle*3.00)*env(t,.002,.112)+.10*sine(4.001*cycle)*env(t,.002,.052)
    x += .03*noise(t,22)*env(t,.0014,.013)
    put(b,x*np.clip((d+.07-t)/.07,0,1),v*.205,0)

def perc(b,kind,v=1):
    if kind=='kick':
        t=times(.35)
        x = sine(64*t+1.53*(-np.expm1(-63*t)))*env(t,.001,.076)
        x += .14*noise(t,16)*env(t,.0006,.008)
        put(b,x,.23*v)
    if kind=='rim':
        t=times(.19)
        x = (sine(t*512)+.58*sine(t*844)+.29*sine(t*1418))*env(t,.00033,.015)
        x += .62*noise(t,5)*env(t,.00034,.009)
        put(b,x,.085*v,.23)
    if kind=='conga':
        t=times(.34)
        c = t*178+.68*(-np.expm1(-47*t))
        x = (sine(c)+.60*sine(c*1.49)+.13*sine(c*2.62))*env(t,.001,.055)
        put(b,x,.091*v,-.28)
    if kind=='shaker':
        t=times(.14)
        x = noise(t,2)-.35*noise(t,3)
        x = np.diff(x,prepend=x[0])
        x = x/np.std(x)
        put(b-.019,x*env(t,.009,.023),.027*v,.41)
    if kind=='clap':
        t=times(.22)
        x = noise(t,6)
        x = x - .72*np.roll(x,9)
        put(b,x*(env(t,.0005,.039)+np.roll(env(t,.0006,.020),490)),.046*v,-.19)

# Each arrangement has exactly 15 bars at 120 BPM. Every third bar is a cut.
# Patterns are paired with independent melodic gestures, pauses and pickups.
bars = [
    [
      ("F6","sun"), ("Am","theft"), ("A","blink"),
      ("Dm","chase"), ("Gm","chase"), ("A","skip"),
      ("Dm","sneak"), ("G","sneak"), ("C9","chime"),
      ("F","sun"), ("Bb","tick"), ("Bbm","tick"),
      ("Dm","stare"), ("Eo","stare"), ("A","cliff"),
    ],[
      ("Dm","stare"), ("Eo","sneak"), ("A","blink"),
      ("Dm","sneak"), ("G","sneak"), ("C+","turn"),
      ("F","chase"), ("D","chase"), ("Gm","skip"),
      ("F6","dance"), ("Bb","dance"), ("C9","dance"),
      ("F","sink"), ("C","sink"), ("F6","comic"),
    ]
]
# Triples: beat within the bar, MIDI note and relative force.
melody = [
    [
      [(0,72,.80),(.53,77,.93),(1.54,76,.58),(2.03,72,.61),(3.50,69,.65)],
      [(0,72,.68),(.55,76,.63),(1,79,.76),(1.56,81,.62)],
      [(1.0,64,.55),(1.55,61,.64),(3.51,57,.58)],
      [(0,62,.92),(.5,65,.66),(1.5,69,.71),(2.5,72,.80),(3.27,69,.48)],
      [(0,67,.67),(.53,70,.63),(1.53,74,.72),(2.5,70,.70),(3.51,67,.48)],
      [(0,64,.82),(.51,65,.60),(1,64,.58),(2,61,.67),(2.54,57,.64)],
      [(0,62,.76),(.56,69,.64),(1.55,65,.53),(3.5,62,.58)],
      [(0,59,.60),(.52,62,.61),(2.53,65,.56),(3.50,69,.69)],
      [(0,67,.66),(.53,72,.64),(2,76,.58),(3.54,72,.61)],
      [(0,77,.74),(1.54,76,.56),(2.04,72,.55),(3.5,69,.57)],
      [(0,70,.59),(1.53,65,.47),(2.53,62,.46)],
      [(0,61,.63),(.54,65,.54),(1.51,68,.59),(3,70,.66)],
      [(0,69,.81),(.5,65,.63),(2.52,62,.64)],
      [(0,64,.68),(1,67,.48),(2,70,.58),(3,73,.61)],
      [(0,76,.58),(.50,79,.68),(2,82,.92)],
    ],[
      [(0,69,.85),(.53,65,.68),(2.56,62,.54)],
      [(0,64,.63),(.55,67,.57),(2.55,70,.55)],
      [(0,69,.72),(.50,64,.65),(2,61,.50),(3.52,57,.58)],
      [(0,62,.76),(.55,69,.63),(1.55,65,.51),(3.51,62,.58)],
      [(0,59,.62),(.53,62,.54),(2.54,65,.51),(3.50,69,.66)],
      [(0,68,.69),(.50,72,.75),(1.0,76,.64),(1.50,80,.72)],
      [(0,77,.78),(.54,76,.71),(1.5,72,.56),(3.5,69,.61)],
      [(0,74,.83),(.54,72,.65),(1.5,69,.61),(3.5,66,.66)],
      [(0,67,.73),(.54,70,.63),(1,74,.60),(2.54,76,.62),(3.54,79,.7)],
      [(0,77,.82),(.50,81,.69),(1.50,84,.69),(2.52,81,.65),(3,77,.71)],
      [(0,74,.77),(.50,77,.72),(1.5,82,.76),(2.50,81,.60),(3.52,77,.64)],
      [(0,76,.67),(.51,79,.76),(1.52,84,.76),(2.51,79,.64),(3,76,.67)],
      [(0,72,.72),(.51,69,.56),(2.52,65,.51)],
      [(0,64,.58),(1.5,62,.57),(2,60,.55)],
      [(0,53,.73),(.54,57,.66),(1.03,60,.56),(2.27,77,.83)],
    ]
]

def bar(i,ch,pattern,part):
    b = i*4
    r = chords[ch][0]
    fifth = r+7 if r<41 else r-5
    for pos,n,v in melody[part][i]:
        mallet(b+pos,n,v,sustain=1.8 if pattern in ('chime','cliff') else 1)
    if pattern in ('sun','chime','theft'):
        bass(b,r,.74,.66)
        brush(b,ch,.84,.64)
        brush(b+1.56,ch,.55,.13,-1)
        if pattern!='theft':
            bass(b+2.55,fifth,.55,.28)
            brush(b+2.5,ch,.58,.21)
            for x in range(8):
                perc(b+x*.5,'shaker',.39 if x%2 else .25)
    if pattern in ('chase','skip','dance','tick','sneak'):
        dance = pattern=='dance'
        soft = pattern in ('tick','sneak')
        bass(b,r,.78 if soft else .96,.30)
        bass(b+2,fifth,.64 if soft else .83,.245)
        if not soft:
            bass(b+1.54,r+12,.51,.155)
            bass(b+3.51,r+12,.58,.15)
        for pos in range(4):
            t=b+pos
            perc(t,'shaker',.76 if dance else .32)
            perc(t+.53,'shaker',1.0 if dance else .60)
            if pos%2:
                perc(t,'rim',.53 if soft else .93)
                if dance: perc(t,'clap',.76)
            if dance or (not soft and not pos%2): perc(t,'kick',.84)
            if not soft or pos in (0,2):
                brush(t+.53,ch,.91 if dance else .67,.112,(-1)**pos)
            if dance and pos%2:
                brush(t+.81,ch,.45,.071,-1)
                perc(t+.27,'shaker',.44)
        if not soft:
            for x in (1.76,3.54,3.78): perc(b+x,'conga',.63)
        if pattern=='tick':
            for j in (0,2): perc(b+j,'rim',.5)
        if pattern=='skip':
            brush(b+3.50,'C' if part else 'A',.77,.16)
    if pattern in ('sink','stare','blink','turn'):
        bass(b,r,.8,.29)
        brush(b,ch,.77,.24)
        if pattern in ('sink','stare'):
            bass(b+2,fifth,.61,.28)
            brush(b+2.49,ch,.60,.13,-1)
            for k in [1,3]: perc(b+k,'rim',.45)
        if pattern=='sink':
            for k in [1.50,2.77,3.51]: perc(b+k,'conga',.55)
    if pattern in ('theft','turn'):
        perc(b+2,'rim',1)
        perc(b+2.27,'conga',.6)
        bass(b+2.54,40,.75,.22)
    if pattern=='cliff':
        bass(b,r,.75,.28)
        brush(b,ch,.69,.19)
        bass(b+2,r,1.18,.74)
        brush(b+2,'Eo',1.45,.65)
        perc(b+2,'kick',1.13)
        for k in (64,67,73): mallet(b+2,k,.52,-.22,1.85)
    if pattern=='comic':
        bass(b,r,.80,.4)
        brush(b,ch,.75,.23)
        perc(b+1.52,'rim',.7)
        bass(b+2.24,29,1.05,.34)
        brush(b+2.24,'F6',1.05,.24)
        # One upward gliding pluck as the last soap bubble pops.
        t=times(.41)
        put(b+2.24,sine(698*t-3.1*(-np.expm1(-74*t)))*env(t,.002,.059),.114,.27)

def ambience():
    # Short stereo wood-room response with early reflections and dark tail.
    t=times(.85)
    dry=mix.mean(axis=1)
    for c in range(2):
        ir=noise(t,7)*env(t,.025,.113)
        ir[:round(.015*SR)]=0
        ir *= .070/np.linalg.norm(ir)
        for delay,v in [(0.019,.063),(.028,.047),(.044,.045),(.073,.035)]:
            ir[round(SR*(delay+rng.uniform(0,.006)))]+=v
        size=1 << (N+len(ir)).bit_length()
        mix[:,c] += np.fft.irfft(np.fft.rfft(dry,size)*np.fft.rfft(ir,size),size)[:N]

for part in (0,1):
    rng = np.random.default_rng(92173+part)
    mix = np.zeros((N,2))
    for i,(ch,pattern) in enumerate(bars[part]):
        bar(i,ch,pattern,part)
    ambience()
    mix = np.tanh(mix*1.57)
    # Match the two beds at about -18.5 LUFS for a shared dialogue mix.
    mix *= .0965 / np.sqrt(np.mean(mix**2))
    mix *= min(1.,.79/np.max(np.abs(mix)))
    mix[-4800:] *= np.linspace(1,0,4800)[:,None]
    mix[:96] *= np.linspace(0,1,96)[:,None]
    print(part+1, 20*np.log10(np.max(np.abs(mix))), 20*np.log10(np.sqrt(np.mean(mix**2))))
    with wave.open(str(out_dir/f"titel{part+1}.wav"),"wb") as w:
        w.setparams((2,2,SR,N,"NONE","not compressed"))
        w.writeframes(np.rint(mix*32767).astype('<i2').tobytes())
