# AlmatPro · Телефоннан монтаж (Claude)

Claude-қа арналған скилл + движок: сөйлеп тұрған вертикаль видеоны (talking head) Reels-ке монтаждайды.
Телефондағы Claude қолданбасынан жұмыс істейді — движокты Claude бұлтта өзі орнатады.

**Стиль:** паузасыз тығыз кесу · кесуде крупность ауысады · баяу zoom · субтитр «ақ кіші жол + шабдалы ірі акцент сөз» ·
әр фразаға 3D эмодзи · жұмсақ поп/вуш дыбыстары · дауыс −14 LUFS. Қазақша және орысша.

## Қалай қолданамыз

1. Claude қолданбасын жүкте (App Store / Google Play), **Pro** подписка.
2. Настройки → Возможности → **«Выполнять код в облаке»** қосулы.
3. Жаңа чат → видеоны тірке → мына промптты жаз:

```
Мына видеоны github.com/almat-pro/almatpro-telefon нұсқаулығы бойынша монтажда.
Репозиторийді сканерле, SKILL.md-ні оқы да, бәрін соның бойынша жаса.
```

4. Бірінші нұсқаны қара да, түзетуді мәтінмен, дауыспен не скриншотпен жаз.
5. Ұнаса: «Барлық соңғы өзгертулерді скиллге сақта, атын „менің монтажым“ деп қой» → чаттағы «Сохранить».
   Келесі видеоларға: «„менің монтажым“ скиллін қосып, мына видеоны монтажда».

## Құрамы

- `SKILL.md` — Claude-қа нұсқаулық
- `tm.py` — движок: setup · prep · transcribe · cut · verify · plan · show · render · sheet
- `sfx/` — дыбыс эффектілері (движок өзі генерациялайды, лицензиясыз)
- `fonts/` — Montserrat (SIL OFL 1.1, `fonts/OFL.txt`)
- `emoji/` — 99 жиі эмодзи, Google Noto Emoji 3D (SIL OFL 1.1), тізімі `emoji/list.txt`

`python3 tm.py setup` жүктейді: faster-whisper (сөзді тану), OpenCV (бетті табу), Pillow,
Интернет жабық болса да жұмыс істейді: шрифт, эмодзи, дыбыс репода, ал сөзді тану орнына видеоның дайын мәтіні қолданылады.

## Компьютерден

```bash
git clone https://github.com/almat-pro/almatpro-telefon && cd almatpro-telefon
python3 tm.py setup
python3 tm.py prep video.mp4 ~/reel && python3 tm.py transcribe ~/reel --lang kk
python3 tm.py cut ~/reel && python3 tm.py plan ~/reel
python3 tm.py render ~/reel --out ~/reel/монтаж.mp4
```

Автор: Алмат Мырза · [@almat.myrza](https://instagram.com/almat.myrza) · MIT лицензия
