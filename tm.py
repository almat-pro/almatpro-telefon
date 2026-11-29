#!/usr/bin/env python3
"""telefon-montazh — сөйлеп тұрған адамның вертикаль видеосын Reels-ке монтаждау.

Стиль (Алмат v5): паузасыз тығыз кесу, кесуде крупность ауысады, әр кесіндіде баяу zoom,
субтитр — толық фраза: ақ кіші жол + ірі акцент сөз (шабдалы #FFC79A), әр фразаға 3D эмодзи,
жұмсақ SFX, b-roll, дауыс −14 LUFS. Қазақша және орысша.

usage: python3 tm.py <команда> ...
  setup                                  тәуелділіктер, шрифттер, SFX
  prep VIDEO|URL W                           1080×1920, 30 fps → W/src.mp4, W/a16.wav
  transcribe W [--lang kk] [--prompt ..] [--model large-v3]   → W/words_src.json
  align W --text мәтін.txt               whisper жоқ болса: дайын мәтінді уақытқа тарату
  cut W [--drop 4.1-5.3 ...] [--keep 7.2 ...] [--speed 1.0]    → W/segs.json, W/words.json
  verify W                               нарезканы қайта тыңдап, қалған қателерді табу
  plan W                                 → W/plan.json (фразалар, акцент, эмодзи)
  show W                                 фразаларды уақытымен шығару
  render W --preview                     эскиз: 6 кадр → W/эскиз.jpg (рендерден бұрын)
  render W [--out FILE]                  → дайын mp4
  sheet W --file FILE                    контакт-лист (8 кадр) → FILE_sheet.jpg
"""
import json, os, re, shutil, subprocess, sys, math, wave, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, 'assets')
FONTS = os.path.join(HERE, 'fonts')               # репода бар (интернетсіз де жұмыс істейді)
EMOJI_PACK = os.path.join(HERE, 'emoji')          # 99 жиі эмодзи, 3D Noto
EMOJI = os.path.join(ASSETS, 'emoji')             # қалғаны керек кезде жүктеледі
SFX = os.path.join(HERE, 'sfx')
W_, H_, FPS = 1080, 1920, 30

FONT_URLS = {
    'Montserrat-SemiBold.ttf': 'https://raw.githubusercontent.com/JulietaUla/Montserrat/master/fonts/ttf/Montserrat-SemiBold.ttf',
    'Montserrat-ExtraBold.ttf': 'https://raw.githubusercontent.com/JulietaUla/Montserrat/master/fonts/ttf/Montserrat-ExtraBold.ttf',
    'Montserrat-LightItalic.ttf': 'https://raw.githubusercontent.com/JulietaUla/Montserrat/master/fonts/ttf/Montserrat-LightItalic.ttf',
}
EMOJI_URL = 'https://raw.githubusercontent.com/googlefonts/noto-emoji/main/{kind}/png/512/emoji_u{code}.png'

# дизайн (өзгерту — осы жерде)
PEACH = (255, 199, 154)          # #FFC79A акцент
WHITE = (255, 255, 255)
SMALL_PX, BIG_PX = 56, 124       # кіші жол / акцент сөз
TEXT_W = 820                     # мәтіннің ең үлкен ені (Instagram батырмаларына тимейді)
TEXT_CX = 530                    # мәтін ортасы (оң жақтағы батырмалардан сәл солға)
CAP_TOP = 1160                   # субтитр блогының жоғарғы шеті
EMOJI_PX = 190
FILLERS = {'э', 'ээ', 'эээ', 'эм', 'эмм', 'мм', 'ммм', 'м', 'а', 'аа', 'ааа', 'ыы', 'ы', 'хм', 'ә', 'әә',
           'um', 'uh', 'erm', 'mm', 'hmm'}
SOFT = {'ну', 'вот', 'короче', 'типа', 'енді', 'яғни', 'сонымен', 'жаңағы', 'осылай'}
STOP = {'и', 'в', 'на', 'с', 'а', 'но', 'что', 'это', 'не', 'я', 'ты', 'мы', 'он', 'она', 'же', 'ли', 'бы', 'по',
        'к', 'у', 'из', 'за', 'для', 'от', 'до', 'да', 'мен', 'сен', 'ол', 'біз', 'бұл', 'сол', 'және', 'де', 'да',
        'ма', 'ме', 'ба', 'бе', 'па', 'пе', 'ғой', 'қой', 'ал', 'бір', 'осы', 'деп', 'керек', 'бар', 'жоқ'}


def download(url, path):
    try:
        urllib.request.urlretrieve(url, path)
    except Exception:
        if os.path.exists(path):
            os.remove(path)
        if shutil.which('curl'):
            r = subprocess.run(['curl', '-sfL', '-o', path, url])
            if r.returncode == 0:
                return
        raise


def read_wav16(path):
    import numpy as np
    with wave.open(path) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32) / 32768
    return x


def sh(*a, **k):
    return subprocess.run([str(x) for x in a], check=True, **k)


def ffmpeg_bin():
    if shutil.which('ffmpeg'):
        return 'ffmpeg'
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit('ffmpeg табылмады: python3 tm.py setup')


FF = None


def ff(*args):
    global FF
    FF = FF or ffmpeg_bin()
    sh(FF, '-hide_banner', '-loglevel', 'error', '-y', *args)


def jload(p):
    return json.load(open(p, encoding='utf-8'))


def jsave(o, p):
    json.dump(o, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def norm(s):
    return re.sub(r'[^\w]', '', s.lower())


def opt(args, name, default=None, many=False):
    vals = []
    i = 0
    while i < len(args):
        if args[i] == name and i + 1 < len(args):
            vals.append(args[i + 1]); i += 2
        else:
            i += 1
    if many:
        return vals
    return vals[-1] if vals else default


# ═════════ setup ═════════
def cmd_setup(args):
    """интернет жабық болса да істейді: жоқ нәрсені ғана айтады"""
    for mod, pkg in [('numpy', 'numpy'), ('PIL', 'pillow'), ('cv2', 'opencv-python-headless<5'),
                     ('faster_whisper', 'faster-whisper')]:
        try:
            __import__(mod); continue
        except ImportError:
            pass
        r = subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', pkg], capture_output=True)
        if r.returncode:
            print(f'⚠ {pkg} орнатылмады (интернет жабық?)')
    if not shutil.which('ffmpeg'):
        subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'imageio-ffmpeg'], capture_output=True)
    os.makedirs(FONTS, exist_ok=True)
    for name, url in FONT_URLS.items():
        p = os.path.join(FONTS, name)
        if not os.path.exists(p):
            try:
                download(url, p)
            except Exception:
                print('⚠ шрифт жүктелмеді:', name)
    make_sfx()
    have = {}
    for mod in ('numpy', 'PIL', 'cv2', 'faster_whisper'):
        try:
            __import__(mod); have[mod] = True
        except ImportError:
            have[mod] = False
    print('setup · ffmpeg:', 'бар' if (shutil.which('ffmpeg') or have_ffmpeg()) else 'ЖОҚ',
          '· ', ' '.join(f"{k}:{'✓' if v else '✗'}" for k, v in have.items()))
    if not have['faster_whisper']:
        print('→ whisper жоқ: пайдаланушыдан видеоның мәтінін сұра да, `align W --text мәтін.txt` қолдан')


def have_ffmpeg():
    try:
        ffmpeg_bin(); return True
    except SystemExit:
        return False


def make_sfx():
    """жұмсақ SFX-ті өзіміз генерациялаймыз (лицензия мәселесі жоқ)"""
    import numpy as np
    os.makedirs(SFX, exist_ok=True)
    sr = 48000

    def save(name, x):
        p = os.path.join(SFX, name)
        if os.path.exists(p):
            return
        x = x / (np.abs(x).max() + 1e-9) * 0.6
        with wave.open(p, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((x * 32767).astype('<i2').tobytes())

    t = np.arange(int(sr * 0.09)) / sr
    f = 880 * np.exp(-t * 18) + 380
    save('pop.wav', np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 45))
    t = np.arange(int(sr * 0.03)) / sr
    save('tick.wav', np.sin(2 * np.pi * 2600 * t) * np.exp(-t * 220))
    n = int(sr * 0.42)
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(n)
    env = np.sin(np.linspace(0, np.pi, n)) ** 2
    k = np.linspace(40, 4, n).astype(int)          # төменгі жиілік сүзгісі баяу ашылады
    cs = np.cumsum(np.insert(noise, 0, 0))
    idx = np.arange(n)
    lo = np.maximum(idx - k, 0)
    sm = (cs[idx + 1] - cs[lo]) / (idx + 1 - lo)
    save('whoosh.wav', sm * env)


# ═════════ prep ═════════
DRIVE_HELP = (
    'Google Drive видеосы жүктелмеді. Пайдаланушыға қарапайым тілмен айт:\n'
    ' 1) Drive-та видеоның үш нүктесі → «Настроить доступ» → «Все, у кого есть ссылка» → сілтемені қайта жібер;\n'
    ' 2) әлде бұл сессияда интернет жабық: чатта — Настройки → Возможности → интернетке рұқсат (барлық домендер\n'
    '    не drive.google.com, drive.usercontent.google.com қос), сосын ЖАҢА чат; Code-та — среда желісі «Полный»;\n'
    ' 3) не видеоны чатқа тікелей тіркесін (жеңілірек болса).')


def is_video(path):
    try:
        with open(path, 'rb') as f:
            head = f.read(64)
    except OSError:
        return False
    return os.path.getsize(path) > 50_000 and not head.lstrip().lower().startswith((b'<!doctype', b'<html'))


def fetch(url, W):
    """Google Drive / тура сілтеме → W/input.mp4 (gdown болмаса — тура жүктеу)"""
    out = f'{W}/input.mp4'
    fm = re.search(r'/folders/([\w-]{20,})', url)
    if fm:                                             # папка сілтемесі → ішіндегі видеоны табамыз
        try:
            try:
                import gdown
            except ImportError:
                subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'gdown'], capture_output=True)
                import gdown
            files = gdown.download_folder(id=fm.group(1), output=f'{W}/_folder', quiet=True, skip_download=True) or []
        except Exception:
            files = []
        vids = [f for f in files if os.path.splitext(f.path)[1].lower() in ('.mp4', '.mov', '.m4v', '.mkv', '.webm')]
        if not vids:
            sys.exit(DRIVE_HELP + '\n (Папкада видео табылмады не папка жабық. Видеоның өз сілтемесін жіберуін сұра.)')
        if len(vids) > 1:
            print('Папкада бірнеше видео:', ', '.join(os.path.basename(v.path) for v in vids),
                  '— біріншісі алынды. Басқасы керек болса, пайдаланушыдан сол видеоның сілтемесін сұра.')
        url = f'https://drive.google.com/file/d/{vids[0].id}/view'
    m = re.search(r'(?:/d/|id=|/file/d/)([\w-]{20,})', url)
    if ('drive.google' in url or 'docs.google' in url) and m:
        fid = m.group(1)
        ok = False
        try:
            try:
                import gdown
            except ImportError:
                subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'gdown'], capture_output=True)
                import gdown
            ok = bool(gdown.download(id=fid, output=out, quiet=True)) and is_video(out)
        except Exception:
            ok = False
        if not ok:                                     # gdown жоқ/істемесе — тура сілтеме (үлкен файлдарға confirm=t)
            for u in (f'https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t',
                      f'https://drive.google.com/uc?export=download&id={fid}&confirm=t'):
                if shutil.which('curl'):
                    subprocess.run(['curl', '-sfL', '--max-time', '600', '-o', out, u], capture_output=True)
                else:
                    try:
                        urllib.request.urlretrieve(u, out)
                    except Exception:
                        pass
                if is_video(out):
                    ok = True; break
        if not ok:
            if os.path.exists(out):
                os.remove(out)
            sys.exit(DRIVE_HELP)
    else:
        try:
            download(url, out)
        except Exception:
            sys.exit(DRIVE_HELP)
        if not is_video(out):
            sys.exit(DRIVE_HELP)
    print('жүктелді:', round(os.path.getsize(out) / 1048576, 1), 'МБ')
    return out


def cmd_prep(args):
    src, W = args[0], args[1]
    os.makedirs(W, exist_ok=True)
    if src.startswith('http'):
        src = fetch(src, W)
    vf = (f'scale={W_}:{H_}:force_original_aspect_ratio=increase,crop={W_}:{H_},fps={FPS},setsar=1')
    ff('-i', src, '-vf', vf, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-pix_fmt', 'yuv420p',
       '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', f'{W}/src.mp4')
    ff('-i', f'{W}/src.mp4', '-vn', '-ac', '1', '-ar', '16000', f'{W}/a16.wav')
    print('prep ok →', W)


# ═════════ transcribe ═════════
def whisper_words(wav, lang, prompt, model):
    from faster_whisper import WhisperModel
    m = WhisperModel(model, device='auto', compute_type='int8')
    segs, _ = m.transcribe(read_wav16(wav), language=lang, word_timestamps=True, initial_prompt=prompt or None,
                           vad_filter=False, condition_on_previous_text=False, beam_size=5)
    out = []
    for s in segs:
        for w in s.words or []:
            t = w.word.strip()
            if t:
                out.append({'w': t, 's': round(w.start, 3), 'e': round(w.end, 3), 'p': round(w.probability, 2)})
    return out


def cmd_transcribe(args):
    W = args[0]
    lang = opt(args, '--lang', 'kk')
    words = whisper_words(f'{W}/a16.wav', lang, opt(args, '--prompt'), opt(args, '--model', 'large-v3'))
    jsave(words, f'{W}/words_src.json')
    jsave({'lang': lang}, f'{W}/meta.json')
    print_words(words)
    print(f'\n{len(words)} сөз → {W}/words_src.json')


def print_words(words):
    line, t0 = [], None
    for i, w in enumerate(words):
        if t0 is None:
            t0 = w['s']
        line.append(f"{w['w']}")
        if len(line) >= 10 or i == len(words) - 1:
            print(f'[{t0:6.2f}] #{i - len(line) + 1:<4} ' + ' '.join(line))
            line, t0 = [], None


# ═════════ align (whisper жоқ кезде) ═════════
def cmd_align(args):
    """пайдаланушының мәтінін дыбыс энергиясы бойынша уақытқа таратады → words_src.json"""
    import numpy as np
    W = args[0]
    tf = opt(args, '--text')
    text = open(tf, encoding='utf-8').read() if tf and os.path.exists(tf) else (tf or '')
    words = text.split()
    if not words:
        sys.exit('мәтін бос: --text файл.txt немесе --text "мәтін"')
    x = read_wav16(f'{W}/a16.wav')
    hop = 160
    n = len(x) // hop
    db = 20 * np.log10(np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12))
    thr = max(np.percentile(db, 10) + 8, np.percentile(db, 97) - 32)
    v = db > thr
    ivs, k = [], 0                                   # сөйлеу аралықтары (10 мс)
    while k < n:
        if v[k]:
            j = k
            while j < n and (v[j] or (j + 15 < n and v[j:j + 15].any())):
                j += 1
            if j - k >= 8:
                ivs.append([k / 100, j / 100])
            k = j
        else:
            k += 1
    if not ivs:
        sys.exit('дыбыс табылмады')
    total = sum(e - s for s, e in ivs)
    w8 = [len(norm(w)) + 2 for w in words]
    per = total / sum(w8)
    out, ii, t = [], 0, ivs[0][0]
    for w, q in zip(words, w8):
        d = q * per
        if ivs[ii][1] - t < d * 0.6 and ii + 1 < len(ivs):   # сөз аралыққа сыймаса — келесі аралыққа
            ii += 1; t = ivs[ii][0]
        e = min(t + d, ivs[ii][1]) if ii + 1 < len(ivs) else t + d
        out.append({'w': w, 's': round(t, 3), 'e': round(max(e, t + 0.08), 3), 'p': 1.0})
        t = e
    jsave(out, f'{W}/words_src.json')
    if not os.path.exists(f'{W}/meta.json'):
        jsave({'lang': opt(args, '--lang', 'kk')}, f'{W}/meta.json')
    print(f'{len(out)} сөз {len(ivs)} сөйлеу аралығына таратылды → words_src.json (уақыты шамамен)')
    print_words(out)


# ═════════ cut ═════════
def parse_ranges(vals):
    r = []
    for v in vals:
        for part in v.split(','):
            a, b = part.split('-')
            r.append((float(a), float(b)))
    return r


def auto_drop(words):
    """паразиттер, үзілген сөздер, қайталау/дубль — дубльде СОҢҒЫСЫ қалады"""
    drop, why = set(), {}
    n = [norm(w['w']) for w in words]
    for i, w in enumerate(words):
        if n[i] in FILLERS or n[i] == '':
            drop.add(i); why[i] = 'паразит'
        elif w['w'].rstrip('.,!?…').endswith('-'):
            drop.add(i); why[i] = 'үзілген'
    for i in range(len(words)):
        if i in drop:
            continue
        for j in range(i + 1, min(i + 14, len(words) - 1)):
            if words[j]['w'].startswith('-') or words[i]['w'].endswith('-'):
                continue                                   # қайт-қайт, тез-тез — қайталау емес
            near = j - i <= 3                              # «мен бүгін… мен бүгін айтам» — жақын қайталау
            g3 = j + 2 < len(words) and n[i + 1:i + 3] == n[j + 1:j + 3] and all(n[i:i + 3])
            g2 = j + 1 < len(words) and n[i + 1] == n[j + 1]
            if n[i] and len(n[i]) >= 2 and n[i] == n[j] and (g3 or (near and (g2 or j == i + 1))):
                for k in range(i, j):
                    if k not in drop:
                        drop.add(k); why[k] = 'дубль'
                break
    return drop, why


def cmd_cut(args):
    W = args[0]
    words = jload(f'{W}/words_src.json')
    speed = float(opt(args, '--speed', '1.0'))
    manual = parse_ranges(opt(args, '--drop', many=True))
    keep_t = [float(x) for x in opt(args, '--keep', many=True)]
    drop, why = auto_drop(words)
    for i, w in enumerate(words):
        mid = (w['s'] + w['e']) / 2
        if any(a <= mid <= b for a, b in manual):
            drop.add(i); why[i] = 'қолмен'
        if any(w['s'] - 0.05 <= t <= w['e'] + 0.05 for t in keep_t):
            drop.discard(i); why.pop(i, None)
    soft = [i for i, w in enumerate(words) if norm(w['w']) in SOFT and i not in drop]
    kept = [i for i in range(len(words)) if i not in drop]
    if not kept:
        sys.exit('сөз қалмады')
    pad0, pad1, gap_max = 0.06, 0.08, 0.30
    segs = []
    for i in kept:
        w = words[i]
        s, e = max(0, w['s'] - pad0), w['e'] + pad1
        prev_dropped = segs and any(k in drop for k in range(segs[-1][2] + 1, i))
        if segs and not prev_dropped and s - segs[-1][1] < gap_max:
            segs[-1][1] = max(segs[-1][1], e); segs[-1][2] = i
        elif segs and s <= segs[-1][1]:            # тиіп тұр, бірақ арасында кесілген сөз бар
            mid = (words[segs[-1][2]]['e'] + w['s']) / 2
            segs[-1][1] = mid; segs.append([mid, e, i])
        else:
            segs.append([s, e, i])
    segs = split_silence(W, segs, [words[i] for i in kept])
    out, t = [], 0.0
    kw = []
    for s, e, _ in segs:
        out.append({'s': round(s, 3), 'e': round(e, 3), 'o': round(t, 3)})
        for i in kept:
            w = words[i]
            if s <= (w['s'] + w['e']) / 2 <= e:
                kw.append({'w': w['w'], 's': round(t + (w['s'] - s) / speed, 3), 'e': round(t + (w['e'] - s) / speed, 3), 'src': i})
        t += (e - s) / speed
    jsave({'speed': speed, 'segs': out, 'dur': round(t, 3)}, f'{W}/segs.json')
    jsave(kw, f'{W}/words.json')
    src_dur = words[-1]['e']
    print(f'кесінді: {len(out)} · {src_dur:.1f}с → {t:.1f}с · темп {len(kw) / t * 60:.0f} сөз/мин (норма 160–210)')
    if why:
        print('\nКЕСІЛДІ:')
        for i in sorted(why):
            print(f"  {words[i]['s']:6.2f}  {words[i]['w']:<14} {why[i]}")
    if soft:
        print('\nСЕН ШЕШ (мағынасына қарай --drop):', ', '.join(f"{words[i]['w']}@{words[i]['s']:.2f}" for i in soft))
    print('\nҚАЛҒАН МӘТІН:\n' + ' '.join(w['w'] for w in kw))


def split_silence(W, segs, kwords, min_sil=0.20, margin=0.07):
    """whisper уақыттары паузаны «жұтып» қояды — дыбыс энергиясы бойынша ішкі паузаларды да кесеміз"""
    import numpy as np
    x = read_wav16(f'{W}/a16.wav')
    hop = 160                                              # 10 мс
    n = len(x) // hop
    rms = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(rms)
    floor, peak = np.percentile(db, 10), np.percentile(db, 97)
    thr = max(floor + 8, peak - 32)
    quiet = db < thr
    out = []
    for s, e, i in segs:
        a, b = int(s * 100), min(n, int(e * 100))
        cuts, k = [], a
        while k < b:
            if quiet[k]:
                j = k
                while j < b and quiet[j]:
                    j += 1
                if (j - k) / 100 >= min_sil and k > a and j < b:
                    cs, ce = k / 100 + margin, j / 100 - margin
                    if not any(w['s'] + 0.04 < ce and w['e'] - 0.04 > cs for w in kwords):
                        cuts.append((cs, ce))
                k = j
            else:
                k += 1
        cur = s
        for cs, ce in cuts:
            out.append([cur, cs, i]); cur = ce
        out.append([cur, e, i])
    return [x for x in out if x[1] - x[0] > 0.05]


# ═════════ verify ═════════
def cmd_verify(args):
    W = args[0]
    segs = jload(f'{W}/segs.json')
    lang = jload(f'{W}/meta.json').get('lang', 'kk') if os.path.exists(f'{W}/meta.json') else 'kk'
    build_voice(W, segs, f'{W}/verify.wav', sr16=True)
    ws = whisper_words(f'{W}/verify.wav', lang, opt(args, '--prompt'), opt(args, '--model', 'large-v3'))
    issues = []
    n = [norm(w['w']) for w in ws]
    for i, w in enumerate(ws):
        if n[i] in FILLERS:
            issues.append((w['s'], f'паразит «{w["w"]}»'))
        if i and n[i] and n[i] == n[i - 1]:
            issues.append((w['s'], f'қайталау «{w["w"]}»'))
        if i and w['s'] - ws[i - 1]['e'] > 0.45:
            issues.append((ws[i - 1]['e'], f'пауза {w["s"] - ws[i - 1]["e"]:.2f}с'))
        if w['p'] < 0.35:
            issues.append((w['s'], f'нечётко «{w["w"]}» — тыңдап тексер'))
    print('ЕСТІЛГЕН:\n' + ' '.join(w['w'] for w in ws) + '\n')
    if not issues:
        print('ЧИСТО'); return
    print('ТЕКСЕР (уақыт — нарезка бойынша; бастапқы уақыт жақшада):')
    for t, msg in issues:
        print(f'  {t:6.2f} ({out2src(segs, t):6.2f})  {msg}')


def out2src(segs, t):
    sp = segs['speed']
    for s in segs['segs']:
        d = (s['e'] - s['s']) / sp
        if s['o'] <= t <= s['o'] + d + 1e-6:
            return s['s'] + (t - s['o']) * sp
    return segs['segs'][-1]['e']


def build_voice(W, segs, out, sr16=False):
    lines, labels = [], []
    for k, s in enumerate(segs['segs']):
        d = s['e'] - s['s']
        f = min(0.015, d / 4)
        lines.append(f"[0:a]atrim={s['s']}:{s['e']},asetpts=PTS-STARTPTS,afade=t=in:d={f},"
                     f"afade=t=out:st={d - f:.4f}:d={f}[a{k}]")
        labels.append(f'[a{k}]')
    tail = f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1"
    if segs['speed'] != 1.0:
        tail += f",atempo={segs['speed']}"
    lines.append(tail + '[v]')
    extra = ['-ac', '1', '-ar', '16000'] if sr16 else ['-ar', '48000']
    ff('-i', f'{W}/src.mp4', '-filter_complex', ';'.join(lines), '-map', '[v]', *extra, out)


# ═════════ plan ═════════
def cmd_plan(args):
    W = args[0]
    kw = jload(f'{W}/words.json')
    phrases, cur = [], []
    for i, w in enumerate(kw):
        cur.append(i)
        txt = ' '.join(kw[j]['w'] for j in cur)
        end_punct = re.search(r'[.!?…]$', w['w'])
        gap = kw[i + 1]['s'] - w['e'] if i + 1 < len(kw) else 9
        if end_punct or gap > 0.35 or len(cur) >= 6 or len(txt) >= 30 or i == len(kw) - 1:
            phrases.append(cur); cur = []
    merged = []                                       # жалғыз қалған сөзді алдыңғы фразаға жабыстыру
    for ph in phrases:
        chars = lambda q: len(' '.join(kw[j]['w'] for j in q))
        if merged and len(ph) == 1 and chars(merged[-1] + ph) <= 42 and len(merged[-1]) < 7:
            merged[-1] = merged[-1] + ph
        else:
            merged.append(ph)
    phrases = merged
    out = []
    for k, ph in enumerate(phrases):
        cand = [j for j in ph if norm(kw[j]['w']) not in STOP]
        digits = [j for j in cand if re.search(r'\d', kw[j]['w'])]
        acc = (digits or sorted(cand, key=lambda j: -len(norm(kw[j]['w']))) or [None])[0]
        out.append({'words': [ph[0], ph[-1]], 'text': ' '.join(kw[j]['w'] for j in ph),
                    'accent': acc, 'style': 'or', 'emoji': ''})
    plan = {'phrases': out, 'hook': None, 'broll': [], 'zoom': [1.0, 1.15], 'sfx': 'auto',
            'cap_top': CAP_TOP}
    if os.path.exists(f'{W}/plan.json') and '--force' not in args:
        jsave(plan, f'{W}/plan.draft.json')
        print('plan.json бар — жаңа черновик: plan.draft.json (--force қайта жазады)')
    else:
        jsave(plan, f'{W}/plan.json')
    show(W, plan, kw)


def show(W, plan=None, kw=None):
    plan = plan or jload(f'{W}/plan.json')
    kw = kw or jload(f'{W}/words.json')
    for k, p in enumerate(plan['phrases']):
        a, b = p['words']
        acc = kw[p['accent']]['w'] if p.get('accent') is not None else '—'
        print(f"{k:>3} [{kw[a]['s']:6.2f}–{kw[b]['e']:6.2f}] {p['text']:<44} акцент: {acc} #{p.get('accent')} {p.get('emoji', '')}")


def cmd_show(args):
    show(args[0])


# ═════════ render: графика ═════════
_font_cache = {}


def font(name, px):
    key = (name, px)
    if key not in _font_cache:
        from PIL import ImageFont
        _font_cache[key] = ImageFont.truetype(os.path.join(FONTS, name), px)
    return _font_cache[key]


STYLE = {'or': ('Montserrat-ExtraBold.ttf', PEACH), 'sc': ('Montserrat-LightItalic.ttf', WHITE),
         'gt': ('Montserrat-SemiBold.ttf', WHITE)}


def text_img(txt, fname, px, color, maxw):
    """мәтін + жұмсақ көлеңке → RGBA (PIL)"""
    from PIL import Image, ImageDraw, ImageFilter
    f = font(fname, px)
    while px > 30 and f.getlength(txt) > maxw:
        px = int(px * 0.92); f = font(fname, px)
    bb = f.getbbox(txt)
    w, h = int(bb[2] - bb[0]) + 60, int(px * 1.35) + 40
    lay = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(lay).text((30 - bb[0], 20), txt, font=f, fill=color + (255,))
    shadow = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    a = lay.split()[3].filter(ImageFilter.GaussianBlur(px / 9))
    shadow.putalpha(a.point(lambda v: int(v * 0.55)))
    base = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    base.alpha_composite(shadow, (0, 4))
    base.alpha_composite(lay)
    return base


def wrap(words, fname, px, maxw):
    lines, cur = [], []
    f = font(fname, px)
    for w in words:
        if cur and f.getlength(' '.join(cur + [w])) > maxw:
            lines.append(' '.join(cur)); cur = []
        cur.append(w)
    if cur:
        lines.append(' '.join(cur))
    return lines


def clean(w):
    return w.rstrip('.,;:…').lstrip('-') or w


def caption_parts(kw, p):
    """фраза → [(PIL img, рөлі)] жоғарыдан төмен"""
    a, b = p['words']
    acc = p.get('accent')
    ws = [clean(kw[j]['w']) for j in range(a, b + 1)]
    parts = []
    if acc is None or not (a <= acc <= b):
        for ln in wrap(ws, 'Montserrat-SemiBold.ttf', 70, TEXT_W):
            parts.append((text_img(ln, 'Montserrat-SemiBold.ttf', 70, WHITE, TEXT_W), 'small'))
        return parts
    k = acc - a
    before, after = ws[:k], ws[k + 1:]
    fname, color = STYLE.get(p.get('style', 'or'), STYLE['or'])
    for ln in wrap(before, 'Montserrat-SemiBold.ttf', SMALL_PX, TEXT_W):
        parts.append((text_img(ln, 'Montserrat-SemiBold.ttf', SMALL_PX, WHITE, TEXT_W), 'small'))
    big = ws[k] if p.get('style', 'or') != 'or' else ws[k].upper()
    parts.append((text_img(big, fname, BIG_PX, color, TEXT_W), 'big'))
    for ln in wrap(after, 'Montserrat-SemiBold.ttf', SMALL_PX, TEXT_W):
        parts.append((text_img(ln, 'Montserrat-SemiBold.ttf', SMALL_PX, WHITE, TEXT_W), 'small'))
    return parts


def emoji_img(e):
    from PIL import Image
    code = '_'.join(f'{ord(c):x}' for c in e if ord(c) != 0xFE0F)
    p = os.path.join(EMOJI_PACK, f'{code}.png')
    if not os.path.exists(p):
        os.makedirs(EMOJI, exist_ok=True)
        p = os.path.join(EMOJI, f'{code}.png')
    if not os.path.exists(p):
        for kind in ('3D', '2D'):
            try:
                download(EMOJI_URL.format(kind=kind, code=code), p); break
            except Exception:
                pass
    if os.path.exists(p):
        return Image.open(p).convert('RGBA').resize((EMOJI_PX, EMOJI_PX), Image.LANCZOS)
    for f in ('/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf', '/usr/share/fonts/noto/NotoColorEmoji.ttf',
              '/System/Library/Fonts/Apple Color Emoji.ttc'):     # жүйелік эмодзи шрифті
        if os.path.exists(f):
            try:
                from PIL import ImageFont, ImageDraw
                fn = ImageFont.truetype(f, 109 if 'Noto' in f else 160)
                im = Image.new('RGBA', (220, 220), (0, 0, 0, 0))
                ImageDraw.Draw(im).text((110, 110), e, font=fn, embedded_color=True, anchor='mm')
                return im.crop(im.getbbox()).resize((EMOJI_PX, EMOJI_PX), Image.LANCZOS)
            except Exception:
                pass
    print('эмодзи табылмады:', e, '— emoji/list.txt ішінен таңда')
    return None


def to_np(img):
    import numpy as np
    a = np.asarray(img, dtype=np.float32)
    rgb = a[..., :3][..., ::-1] * (a[..., 3:4] / 255.0)     # BGR, premultiplied
    return rgb, a[..., 3:4] / 255.0


def blend(frame, rgb, alpha, x, y, op=1.0):
    import numpy as np
    h, w = alpha.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W_, x + w), min(H_, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    sx, sy = x0 - x, y0 - y
    r = rgb[sy:sy + y1 - y0, sx:sx + x1 - x0]
    a = alpha[sy:sy + y1 - y0, sx:sx + x1 - x0] * op
    reg = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = (reg * (1 - a) + r * op).clip(0, 255).astype(np.uint8)


def scaled(rgb, alpha, s):
    import cv2
    if abs(s - 1) < 0.01:
        return rgb, alpha
    h, w = alpha.shape[:2]
    nw, nh = max(2, int(w * s)), max(2, int(h * s))
    return cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR), cv2.resize(alpha, (nw, nh))[..., None]


def ease_pop(u):
    """0→1: 0.6 → 1.06 → 1.0"""
    if u >= 1:
        return 1.0
    if u < 0.6:
        return 0.6 + 0.46 * math.sin(u / 0.6 * math.pi / 2)
    return 1.06 - 0.06 * (u - 0.6) / 0.4


# ═════════ render: бет ═════════
def face_anchor(path):
    import cv2, numpy as np
    if not hasattr(cv2, 'CascadeClassifier'):
        print('opencv 5: бет табылмады, кадр ортасы алынады (pip install "opencv-python-headless<5")')
        return W_ / 2, H_ * 0.38, 400
    det = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
    cap = cv2.VideoCapture(path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 300
    pts = []
    for k in range(16):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * (k + 0.5) / 16))
        ok, fr = cap.read()
        if not ok:
            continue
        g = cv2.cvtColor(cv2.resize(fr, (540, 960)), cv2.COLOR_BGR2GRAY)
        fs = det.detectMultiScale(g, 1.1, 5, minSize=(60, 60))
        if len(fs):
            x, y, w, h = max(fs, key=lambda r: r[2] * r[3])
            pts.append(((x + w / 2) * 2, (y + h / 2) * 2, h * 2))
    cap.release()
    if not pts:
        return W_ / 2, H_ * 0.38, 400
    a = np.median(np.array(pts), axis=0)
    return float(a[0]), float(a[1]), float(a[2])


def cam_matrix(z, face):
    """z — zoom; бет шамамен y≈720-да тұрады, кадр шекарадан шықпайды"""
    import numpy as np
    fx, fy, _ = face
    hw, hh = W_ / 2 / z, H_ / 2 / z
    cx = min(max(fx, hw), W_ - hw)
    cy = min(max(fy + (H_ / 2 - 720) / z, hh), H_ - hh)
    return np.float32([[z, 0, W_ / 2 - z * cx], [0, z, H_ / 2 - z * cy]])


def cover(img, w=W_, h=H_):
    import cv2
    ih, iw = img.shape[:2]
    s = max(w / iw, h / ih)
    r = cv2.resize(img, (int(iw * s + 0.5), int(ih * s + 0.5)), interpolation=cv2.INTER_AREA)
    y, x = (r.shape[0] - h) // 2, (r.shape[1] - w) // 2
    return r[y:y + h, x:x + w]


class Broll:
    def __init__(self, item):
        import cv2
        self.it = item
        self.t0, self.t1 = item['start'], item['end']
        p = item['path']
        self.is_vid = p.lower().endswith(('.mp4', '.mov', '.m4v', '.webm', '.mkv'))
        if self.is_vid:
            self.cap = cv2.VideoCapture(p)
            self.cap.set(cv2.CAP_PROP_POS_MSEC, item.get('from', 0) * 1000)
            self.last = None
            self.vfps = self.cap.get(cv2.CAP_PROP_FPS) or 30
            self.read_n = 0
        else:
            img = cv2.imread(p)
            if img is None:
                raise SystemExit(f'b-roll ашылмады: {p}')
            self.img = self.prep(img)

    def prep(self, img):
        import cv2
        bg = cv2.GaussianBlur(cover(img), (0, 0), 30)
        bg = (bg * 0.55).astype('uint8')
        ih, iw = img.shape[:2]
        s = min(W_ / iw, H_ / ih)
        fg = cv2.resize(img, (int(iw * s), int(ih * s)), interpolation=cv2.INTER_AREA)
        y, x = (H_ - fg.shape[0]) // 2, (W_ - fg.shape[1]) // 2
        bg[y:y + fg.shape[0], x:x + fg.shape[1]] = fg
        return bg

    def frame(self, t):
        import cv2, numpy as np
        u = (t - self.t0) / max(0.01, self.t1 - self.t0)
        if self.is_vid:
            want = int((t - self.t0) * self.vfps) + 1
            while self.read_n < want:
                ok, fr = self.cap.read()
                if not ok:
                    break
                self.last = fr; self.read_n += 1
            base = self.prep(self.last) if self.last is not None else np.zeros((H_, W_, 3), 'uint8')
        else:
            base = self.img
        z = 1.0 + 0.08 * u
        M = np.float32([[z, 0, W_ / 2 * (1 - z)], [0, z, H_ / 2 * (1 - z)]])
        return cv2.warpAffine(base, M, (W_, H_), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


# ═════════ render ═════════
def cmd_render(args):
    import cv2, numpy as np
    W = args[0]
    segs = jload(f'{W}/segs.json')
    plan = jload(f'{W}/plan.json')
    kw = jload(f'{W}/words.json')
    sp, dur = segs['speed'], segs['dur']
    out = opt(args, '--out', f'{W}/монтаж v1.mp4')
    cap_top = plan.get('cap_top', CAP_TOP)
    face = face_anchor(f'{W}/src.mp4')
    print('бет:', [round(x) for x in face])

    # фразалар → графика
    caps = []
    ph = plan['phrases']
    for k, p in enumerate(ph):
        a, b = p['words']
        t0 = max(0.0, kw[a]['s'] - 0.04)
        t1 = kw[ph[k + 1]['words'][0]]['s'] - 0.04 if k + 1 < len(ph) else dur
        t1 = min(t1, kw[b]['e'] + 0.6)
        parts = [(to_np(img), role) for img, role in caption_parts(kw, p)]
        y, items = cap_top, []
        for (rgb, al), role in parts:
            h, w = al.shape[:2]
            items.append({'rgb': rgb, 'a': al, 'x': TEXT_CX - w // 2, 'y': y, 'big': role == 'big'})
            y += h - (34 if role == 'small' else 26)
        em = emoji_img(p['emoji']) if p.get('emoji') else None
        side = len([c for c in caps if c['emoji']]) % 2
        caps.append({'t0': t0, 't1': t1, 'items': items, 'emoji': to_np(em) if em else None,
                     'ex': (250 if side == 0 else 830) - EMOJI_PX // 2, 'ey': cap_top - EMOJI_PX - 10})
    hook = None
    if plan.get('hook'):
        hk = plan['hook']
        items, y = [], 300
        if hk.get('small'):
            rgb, al = to_np(text_img(hk['small'], 'Montserrat-SemiBold.ttf', 60, WHITE, TEXT_W))
            items.append({'rgb': rgb, 'a': al, 'x': TEXT_CX - al.shape[1] // 2, 'y': y}); y += al.shape[0] - 30
        if hk.get('big'):
            rgb, al = to_np(text_img(hk['big'].upper(), 'Montserrat-ExtraBold.ttf', 112, PEACH, TEXT_W))
            items.append({'rgb': rgb, 'a': al, 'x': TEXT_CX - al.shape[1] // 2, 'y': y})
        hook = {'t1': hk.get('dur', 3.0), 'items': items}
    brolls = [Broll(b) for b in plan.get('broll', [])]

    # кесінділер: zoom ауысуы
    zl = plan.get('zoom', [1.0, 1.15])
    seg_z, zi = [], 0
    for s in segs['segs']:
        if (s['e'] - s['s']) / sp >= 0.9 and seg_z:
            zi = (zi + 1) % len(zl)
        seg_z.append(zl[zi])

    preview = '--preview' in args
    if preview:                                        # эскиз: 6 кадр, дыбыссыз, рендерсіз
        picks = [c for c in caps if c['emoji'] is not None] or caps
        step = max(1, len(picks) // 6)
        times = ([1.0] if hook else []) + [min(c['t0'] + 0.45, c['t1'] - 0.05) for c in picks[::step]][:6 - bool(hook)]
        times = sorted(times)
        times = [t for i, t in enumerate(times) if i == 0 or t - times[i - 1] > 1.5]
        targets = {int(t * FPS) for t in times}
        shots = []
    else:
        _render_audio_and_open(W, segs, plan, caps, hook, out)

    cap = cv2.VideoCapture(f'{W}/src.mp4')
    cur_idx, cur = -1, None
    nframes = int(round(dur * FPS)) if not preview else max(targets) + 1
    si = 0
    S = segs['segs']
    enc = None if preview else _ENC[0]
    for n in range(nframes):
        t = n / FPS
        while si + 1 < len(S) and t >= S[si + 1]['o'] - 1e-6:
            si += 1
        s = S[si]
        st = s['s'] + (t - s['o']) * sp
        want = int(round(st * FPS))
        if want < cur_idx:
            cap.set(cv2.CAP_PROP_POS_FRAMES, want); cur_idx = want - 1
        while cur_idx < want:
            if want - cur_idx > 1:
                cap.grab(); cur_idx += 1; continue
            ok, fr = cap.read()
            cur_idx += 1
            if ok:
                cur = fr
        if preview and n not in targets:
            continue
        frame = compose(t, si, s, sp, seg_z, face, cur, brolls, hook, caps)
        if preview:
            shots.append((t, frame)); continue
        enc.stdin.write(frame.tobytes())
        if n % (FPS * 5) == 0:
            print(f'  {t:5.1f}/{dur:.1f}с', flush=True)
    cap.release()
    if preview:
        tiles = []
        for t, fr in shots:
            sm = cv2.resize(fr, (360, 640), interpolation=cv2.INTER_AREA)
            cv2.rectangle(sm, (0, 0), (360, 640), (40, 40, 40), 2)
            cv2.putText(sm, f'{t:.1f}s', (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
            tiles.append(sm)
        sheet = np.hstack(tiles)
        p = f'{W}/эскиз.jpg'
        cv2.imwrite(p, sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
        print('ЭСКИЗ →', p, '— пайдаланушыға жібер, түзетулерін сұра, сосын render')
        return
    enc.stdin.close()
    enc.wait()
    if enc.returncode:
        sys.exit('рендер қатесі')
    mb = os.path.getsize(out) / 1048576
    if mb > 90:                                        # GitHub 100 МБ-тан асқанды қабылдамайды
        tmp = out + '.small.mp4'
        kbps = int(85 * 8192 / max(1.0, dur)) - 200
        ff('-i', out, '-c:v', 'libx264', '-preset', 'veryfast', '-b:v', f'{kbps}k', '-maxrate', f'{kbps}k',
           '-bufsize', f'{2 * kbps}k', '-pix_fmt', 'yuv420p', '-c:a', 'copy', '-movflags', '+faststart', tmp)
        os.replace(tmp, out)
        print(f'{mb:.0f} МБ → {os.path.getsize(out) / 1048576:.0f} МБ (GitHub үшін қысылды)')
    print('ДАЙЫН →', out)


_ENC = [None]


def compose(t, si, s, sp, seg_z, face, cur, brolls, hook, caps):
    import cv2, numpy as np
    seg_len = (s['e'] - s['s']) / sp
    u = min(1.0, (t - s['o']) / max(0.1, seg_len))
    z = seg_z[si] * (1 + 0.05 * u)
    br = next((b for b in brolls if b.t0 <= t < b.t1), None)
    if br:
        frame = br.frame(t)
    else:
        frame = cv2.warpAffine(cur, cam_matrix(z, face), (W_, H_), flags=cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_REPLICATE)
    frame = np.ascontiguousarray(frame)
    if hook and t < hook['t1']:
        op = min(1.0, t / 0.15, (hook['t1'] - t) / 0.2)
        for it in hook['items']:
            blend(frame, it['rgb'], it['a'], it['x'], it['y'], op)
    for c in caps:
        if c['t0'] <= t < c['t1']:
            age = t - c['t0']
            op = min(1.0, age / 0.08, (c['t1'] - t) / 0.08)
            for it in c['items']:
                if it['big'] and age < 0.22:
                    sc = ease_pop(age / 0.22)
                    r, a = scaled(it['rgb'], it['a'], sc)
                    h0, w0 = it['a'].shape[:2]
                    blend(frame, r, a, it['x'] + (w0 - a.shape[1]) // 2, it['y'] + (h0 - a.shape[0]) // 2, op)
                else:
                    blend(frame, it['rgb'], it['a'], it['x'], it['y'], op)
            if c['emoji'] is not None:
                sc = ease_pop(min(1.0, age / 0.28))
                bob = int(6 * math.sin(age * 5))
                r, a = scaled(c['emoji'][0], c['emoji'][1], sc)
                off = (EMOJI_PX - a.shape[1]) // 2
                blend(frame, r, a, c['ex'] + off, c['ey'] + off + bob, op)
    return frame


def _render_audio_and_open(W, segs, plan, caps, hook, out):
    # дыбыс
    voice = f'{W}/voice.wav'
    build_voice(W, segs, voice)
    sfx = []
    if plan.get('sfx', 'auto') == 'auto':
        for c in caps:
            if c['emoji'] is not None:
                sfx.append((c['t0'] + 0.02, 'pop.wav', -14))
        for b in plan.get('broll', []):
            sfx.append((max(0, b['start'] - 0.2), 'whoosh.wav', -16))
        if hook:
            sfx.append((0.05, 'tick.wav', -18))
    elif isinstance(plan.get('sfx'), list):
        sfx = [(x['t'], x['file'], x.get('gain', -14)) for x in plan['sfx']]
    mix = f'{W}/mix.m4a'
    inputs, fl = ['-i', voice], []
    for k, (t, f, g) in enumerate(sfx):
        inputs += ['-i', os.path.join(SFX, f)]
        ms = max(0, int(t * 1000))
        fl.append(f'[{k + 1}:a]aresample=48000,volume={g}dB,adelay={ms}|{ms}[s{k}]')
    labels = '[0:a]' + ''.join(f'[s{k}]' for k in range(len(sfx)))
    fl.append(f'{labels}amix=inputs={len(sfx) + 1}:normalize=0:duration=first,'
              f'loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[m]')
    ff(*inputs, '-filter_complex', ';'.join(fl), '-map', '[m]', '-c:a', 'aac', '-b:a', '192k', mix)

    FF_ = FF or ffmpeg_bin()
    _ENC[0] = subprocess.Popen([FF_, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                                '-s', f'{W_}x{H_}', '-r', str(FPS), '-i', '-', '-i', mix, '-map', '0:v', '-map', '1:a',
                                '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p',
                                '-c:a', 'copy', '-shortest', '-movflags', '+faststart', out], stdin=subprocess.PIPE)


# ═════════ sheet ═════════
def cmd_sheet(args):
    W = args[0]
    f = opt(args, '--file')
    segs = jload(f'{W}/segs.json')
    d = segs['dur']
    sel = '+'.join(f'eq(n\\,{int(d * FPS * (k + 0.5) / 8)})' for k in range(8))
    out = os.path.splitext(f)[0] + '_sheet.jpg'
    ff('-i', f, '-vf', f"select='{sel}',scale=270:480,tile=8x1", '-frames:v', '1', out)
    print('лист →', out)


CMDS = {'setup': cmd_setup, 'align': cmd_align, 'prep': cmd_prep, 'transcribe': cmd_transcribe, 'cut': cmd_cut, 'verify': cmd_verify,
        'plan': cmd_plan, 'show': cmd_show, 'render': cmd_render, 'sheet': cmd_sheet}

if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
        print(__doc__); sys.exit(1)
    CMDS[sys.argv[1]](sys.argv[2:])
