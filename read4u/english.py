"""English inside German text, for a voice that has one model per language (Pocket TTS). Its German model reads
"nice" as "niese" and "Vibe" as "Wiebe". So single words are written the way a German would spell the sound, and
whole English phrases go to the same speaker's English model. VoxCPM2 gets both right by itself."""
import re

from .textprep import _COMMON

# word -> how to write it for a German voice. Only words it gets wrong: Meeting, Team, Link or checken are fine as
# they are. Checked with a phoneme recognizer. German endings are added in _sound.
SOUNDS = dict(pair.split("=") for pair in """
account=äkaunt actually=äktschually anyway=ännieweh app=äpp apps=äpps available=äwehlebel awkward=ohkwörd babe=behb
baby=behbie background=bäckgraund backup=bäckap bag=bägg banger=bänger basically=behsicklie beat=biet
benchmark=benschmark bird=börd black=bläck blame=blehm bluetooth=bluhtuhs boyfriend=beufrend branding=bränding
breakdown=brehkdaun buddy=baddie bug=bagg bugfix=baggfix buggy=baggie build=bild bullshit=bullschitt burger=börger
burn=börn burnout=börnaut button=batten byte=beit cable=kehbel cake=kehk cancel=känßel case=kehs
challenge=tschällensch change=tschehnsch chat=tschätt cheat=tschiet cheater=tschieter choice=tscheuß clean=kliehn
coach=kohtsch coaching=kohtsching code=kohd college=kollitsch cover=kawwer crazy=krehsie creepy=kriepie cringe=krinsch
crush=krasch cut=katt cute=kjuht cutie=kjuhtie daddy=däddie damn=dämm date=deht daytime=dehteim deadline=deddlein
decode=diekohd deep=diep default=difohlt delete=dieliet dirty=dörtie double=dabbel downgeloadet=daungelohdet
download=daunlohd drag=drägg drive=dreiw driver=dreiwer dude=duhd easy=iesie enable=innehbel engine=enndschin
enjoy=indscheu ever=ewwer fake=fehk faken=fehken fame=fehm fan=fänn fancy=fännßie feature=fietscher feedback=fiedbäck
few=fjuh file=feil firewall=feierwohl first=först five=feif flag=flägg flash=fläsch flow=floh food=fuhd foodie=fuhdie
frame=frehm framerate=frehmreht framework=frehmwörk friend=frend friendzone=frendsohn fuck=fack fucking=facking
fun=fann funny=fannie gag=gägg game=gehm gameplay=gehmpleh gamer=gehmer gaming=gehming gap=gäpp gefaked=gefehkt
gefakt=gefehkt gentleman=dschentelmenn ghosten=gohsten gigabyte=gigabeit girl=görl girlfriend=görlfrend glow=gloh
goal=gohl guide=geid guideline=geidlein gym=dschimm hacker=häcker happy=häppie hashtag=häschtägg headline=hedlein
headphones=hedfohns healthy=hellßie highlight=heileit home=hohm homeoffice=hohmoffis homepage=hohmpehtsch
honestly=onnestlie hover=howwer hurt=hört hype=heip image=immitsch insane=insehn insight=innßeit iphone=eifohn
issue=ischuh job=dschobb join=dscheun joint=dscheunt joke=dschohk journey=dschörnie jungle=dschangel just=dschast
key=kie keyboard=kiebord know=noh lady=lehdie lame=lehm language=längwitsch laptop=läpptopp layout=lehaut leak=liek
life=leif lifestyle=leifsteil light=leit like=leik literally=litterellie live=leif livestream=leifstriem loser=luhser
lounge=launsch love=laff lover=lawwer low=loh luck=lack lucky=lackie makeup=mehkap manage=männitsch
management=männitschment mate=meht maybe=mehbie merge=mördsch mergen=mördschen message=messitsch mind=meind
mindset=meindsett mood=muhd moody=muhdie nerd=nörd nerdy=nördie network=nettwörk never=newwer news=njuhs
newsletter=njuhslätter nice=neiß nices=neißes nickname=nicknehm night=neit nightmare=neitmehr noise=neus
obviously=obwießlie office=offis offline=offlein online=onnlein open=ohpen opensource=ohpenßorß outdoor=autdohr
outfit=autfitt outline=autlein output=autputt overall=ohwerohl overkill=ohwerkill overthinking=ohwerßinking
page=pehtsch password=paßwörd performance=pörformenß phone=fohn pipeline=peiplein play=pleh playback=plehbäck
player=plehjer please=plies plug=plagg pluggen=plaggen popup=poppap pride=preid pub=pabb purchase=pörtsches
queen=quien queue=kjuh quicktime=quickteim random=ränndem rating=rehting really=rierlie rebuild=riebild
redflag=reddflägg reel=riel relatable=rilehtebel relationship=rilehschenschipp release=rilies replay=riepleh
request=riquest review=riewjuh ride=reid roast=rohst roommate=ruhmmeht safe=sehf same=sehm save=sehf scan=skänn
scannen=skännen screen=skrien screening=skriening screenshot=skrienschott setup=settap shake=schehk share=schehr
ship=schipp shirt=schört show=schoh showcase=schohkehs side=ßeid sidequest=ßeidquest site=ßeit
situationship=ßitjuehschenschipp skate=skeht skateboard=skehtbord skaten=skehten slack=ßläck slay=ßleh slide=ßleid
slow=ßloh smartphone=smartfohn snake=snehk sneaker=snieker source=ßorß spotlight=spottleit startup=startap
stream=striem streamer=striemer struggeln=straggeln struggle=straggel style=steil stylish=steilisch sucks=ßacks
surf=sörf surfen=sörfen swag=ßwägg sweet=swiet swipe=sweip tagging=tägging teamwork=tiemwörk thanks=ßänks theme=ßiem
think=ßink thread=ßredd thriller=ßriller throw=ßroh throwback=ßrohbäck thumbnail=ßammnehl time=teim timeline=teimlein
timing=teiming together=tugewwer touch=tatsch touchscreen=tatschskrien toy=teu track=träck tracken=träcken trade=trehd
trash=träsch trouble=trabbel true=truh truth=truhß tweet=twiet update=apdeht upgedatet=apgedehtet upgrade=apgrehd
upload=applohd usecase=juhskehs user=juhser username=juhsernehm vibe=weib view=wjuh voice=weuß website=webseit
weekend=wiekend weird=wierd whatever=wottewer whisper=wisper white=weit why=wei wifi=weifei wipe=weip
wireless=weierleß word=wörd work=wörk workflow=wörkfloh workout=wörkaut world=wörld
""".split())

# English words of everyday chats that are no German words. They tell where a phrase starts and ends.
WORDS = set("""
i i'm i'll i've i'd you you're you'll you've your yours he's she's it's its we we're we'll we've they they're their them
the this that that's these those there there's here here's what what's who who's why how when where which
is isn't are aren't were wasn't be been being do don't does doesn't did didn't done have haven't has had can't cannot could
couldn't would wouldn't should shouldn't let's gonna wanna gotta ain't not no nope yes yeah yep and or but because if then
than of to for from with without on off at by into over under about around after before again always never ever
my me mine our ours his him us it as just only very too really maybe probably actually basically literally obviously
one two three first last next more most less much many some any every everything something nothing anything everyone someone
somebody everybody nobody thing things way ways day days night morning week year years time times today tomorrow yesterday now
later soon yet forever
go goes going gone went come comes coming came get gets getting got make makes making made take takes taking took give gives
gave see seen saw look looks looking know knows knew think thinks thought say says said tell told want wants wanted need needs
needed feel feels feeling felt keep keeps try trying tried work works working found ask asked use used play playing
believe care cares mean means meant wait waiting stop stay leave left happen happens happened call talk talking read
write run move live love loved like liked hate hope wish lose lost win won buy pay turn put set forget
remember understand eat sleep watch help thank thanks please sorry welcome hello goodbye bye
good great better best bad worse worst new old big small long short right wrong true false real sure fine okay happy sad mad
crazy weird funny awesome amazing beautiful nice cool cute hot cold hard easy ready done busy tired sick dead alive free
worth enough same different other another own whole little lot sort part point end start beginning
man men guy guys girl girls boy boys people friend friends family life world home house work place food coffee tea water party
money head heart mind hands eyes face god hell fuck fucking shit damn bitch ass wtf omg
worry worries problems idea question answer reason fact luck fun joke story truth matter dude
low high key full out up down back away together alone else whatever anyway random cringe vibe vibes
""".split())

# At least one of these makes a phrase: "nice Feature" is still a German sentence
_GRAMMAR = set("""i i'm i'll i've i'd you you're you'll you've your he's she's it's we we're they they're the this that that's
these those there's here's what what's who who's why how when is isn't are aren't be do don't does doesn't did didn't have has
can't could would should let's gonna wanna gotta not no yes and or but if of to for from with without on off at by about my me
our his us it as just never ever never too""".split())

_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
_CLAUSE = re.compile(r"[^,;:.!?…()–—\"„“”«»]+")
# Of these there are German forms too: sharen, geupdatet, nices. Not of the others: "home" is not in "Homer",
# "safe" not in "Saft" and "file" not in "Filet"
_BENT = set("""cancel chat clean cringe cute download game hype insane join leak like nice random
scan share skate slay stream struggle stylish surf swipe track trash tweet update upgrade upload vibe weird""".split())
_BEFORE = {"": "", "ge": "ge", "up": "ap", "ver": "ver"}
_AFTER = {"": "", "s": "s", "'s": "s", "n": "n", "en": "en", "e": "e", "er": "er", "es": "es", "em": "em", "st": "st",
          "t": "t", "et": "t", "ed": "t", "te": "te", "ten": "ten", "ing": "ing", "ig": "ig", "ige": "ige", "igen": "igen"}


def _is_german(word: str) -> bool:
    return bool(_COMMON["de"].search(word))


def _phrases(sentence: str) -> list[tuple[int, int]]:
    """Where whole English phrases start and end."""
    found = []
    for clause in _CLAUSE.finditer(sentence):
        words = [(m.start() + clause.start(), m.end() + clause.start(), m[0].lower().replace("’", "'"))
                 for m in _WORD.finditer(clause[0])]
        known = [w in WORDS for *_, w in words]
        german = [_is_german(w) for *_, w in words]
        if known[:1] == [True] and sum(known) * 2 >= len(words) and not any(german):
            runs = [(0, len(words))]  # "but the quarterly numbers look terrible"
        else:
            # one unknown word between two English ones belongs to them, "in" and "was" too
            inside = [k or (0 < i < len(words) - 1 and known[i - 1] and known[i + 1] and not german[i])
                      for i, k in enumerate(known)]
            runs, start = [], None
            for i, k in enumerate([*inside, False]):
                if k and start is None:
                    start = i
                elif not k and start is not None:
                    runs.append((start, i))
                    start = None
        found += [(words[a][0], words[b - 1][1]) for a, b in runs
                  if b - a > 1 and any(w in _GRAMMAR for *_, w in words[a:b])]
    return found


def _sound(word: str) -> str | None:
    """How to write an English word for a German voice, also with German endings: gedownloadet, sharen, nices."""
    if word in SOUNDS:
        return SOUNDS[word]
    if word.removesuffix("s") in SOUNDS:
        return SOUNDS[word[:-1]] + "s"
    for before, said in _BEFORE.items():
        for after, end in _AFTER.items():
            stem = word[len(before):len(word) - len(after)]
            if before + stem + after == word:
                for full in (stem, stem + "e", stem[:-1]):  # stream-en, shar-en, chatt-en
                    if after == "n" and full[-2:] not in ("el", "le"):
                        continue  # canceln, strugglen, but share-n is shar-en
                    if full in _BENT and full in SOUNDS and (full != stem[:-1] or stem[-1:] == stem[-2:-1]):
                        return said + SOUNDS[full] + ("et" if end == "t" and SOUNDS[full][-1] in "td" else end)
    return None


def respell(text: str) -> str:
    """Single English words, spelled for a German voice."""
    return _WORD.sub(lambda m: _sound(m[0].lower().replace("\u2019", "'")) or m[0], text)


def pieces(sentence: str) -> list[tuple[str, bool]]:
    """The sentence in order, cut into (text, is it English?). """
    out, last = [], 0
    for start, end in _phrases(sentence):
        while end < len(sentence) and not sentence[end].isalnum() and not sentence[end].isspace():
            end += 1  # its comma or full stop gives the phrase its melody
        out += [(sentence[last:start], False), (sentence[start:end], True)]
        last = end
    out.append((sentence[last:], False))
    return [(t.strip(), en) for t, en in out if re.search(r"\w", t)]
