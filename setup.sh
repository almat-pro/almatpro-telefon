#!/bin/bash
# Claude Code бұлт средасының «Скрипт настройки» өрісіне қойылатын команда (README-де бір жолмен берілген).
apt-get update -qq && apt-get install -y -qq ffmpeg >/dev/null || true
[ -f tm.py ] && python3 tm.py setup || true
