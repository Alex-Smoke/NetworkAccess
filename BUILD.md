# Сборка NetworkAccess v0.5

## Требования

- Windows x64
- Python 3.14.6
- PyInstaller 6.22.3
- PySide6 6.12.1
- Inno Setup 6

## Подготовка

Создать виртуальное окружение и установить зависимости:

python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

## Сборка

Основное приложение собирается из src/gui.py.
Анализатор собирается из src/profile_tester.py.

Для сборки необходимы оригинальные файлы движка
zapret v72.2 и соответствующие файлы списков.

Установщик собирается через NetworkAccess.iss.

## Лицензирование

Собственный код NetworkAccess: GPL-3.0.

Сторонние компоненты сохраняют оригинальные лицензии.

## Оригинальные проекты

- https://github.com/bol-van/zapret
- https://github.com/Flowseal/zapret-discord-youtube
- https://github.com/basil00/WinDivert
- https://cygwin.com/
- https://code.qt.io/cgit/pyside/pyside-setup.git/
- https://download.qt.io/archive/qt/
- https://www.python.org/

Точное соответствие исходников сторонних компонентов
бинарным файлам релиза пока проверяется.
