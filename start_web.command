#!/bin/bash
# Запуск веб-версии SAFEQR (двойной клик или: bash start_web.command)
cd "$(dirname "$0")" || exit 1
if [ ! -d .venv ]; then
  echo "Первый запуск: создаю окружение (1-2 минуты)..."
  python3 -m venv .venv || { echo "Не найден python3. Установите Python с python.org"; read -r; exit 1; }
fi
source .venv/bin/activate
python -m pip install -q -r web/requirements.txt || { echo "Ошибка установки библиотек"; read -r; exit 1; }
python -m web.server
