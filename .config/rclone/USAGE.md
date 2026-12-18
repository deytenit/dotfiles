# Personal Seafile

В dotfiles хранятся только нативные службы macOS и Linux. Выберите **Personal
Seafile** при запуске `python3 bootstrap.py`: pre-хук создаст
`~/.config/rclone/conf.d`, а post-хуки включат и запустят службу нужной ОС.
При повторном bootstrap загруженный LaunchAgent не перезапускается.
Обе службы подключают remote `sf:` в `~/Seafile`.

## Настройка подключения на каждом устройстве

Нужны rclone с поддержкой `mount` и FUSE: macFUSE на macOS, FUSE на Linux.
На macOS установите [официальный бинарник rclone](https://rclone.org/install/#macos-installation)
через официальный установщик в `/usr/local/bin/rclone`. LaunchAgent вызывает
`rclone` по имени и находит его через `PATH`. На Linux
служба ищет rclone в `~/.local/bin`, `/usr/local/bin`, `/usr/bin` и `/bin`.

```sh
rclone --config ~/.config/rclone/conf.d/sf.conf config
chmod 600 ~/.config/rclone/conf.d/sf.conf
```

В мастере создайте remote с именем **sf**, типом **seafile**,
локальным URL сервера, логином и паролем. На macOS для настройки можно использовать
полный путь `/usr/local/bin/rclone`. Конфиги других remotes при этом не меняются.

Сайт, креды и прокси остаются в локальном `~/.config/rclone/conf.d/sf.conf`.
Для прокси добавьте в секцию `[sf]`:

```ini
override.http_proxy = http://127.0.0.1:8080
```

Замените адрес своим. Не добавляйте заполненный конфиг в dotfiles.
Службы явно указывают этот путь через `--config`, независимо от XDG-настроек.
Автоматического чтения `conf.d` у rclone нет; отдельный конфиг можно выбрать
через `--config`. Здесь `conf.d` служит только папкой для явно выбранного файла
`sf.conf`, остальные файлы в ней не загружаются автоматически.

Проверка доступа перед включением службы:

```sh
rclone --config ~/.config/rclone/conf.d/sf.conf lsd sf:
```

## Запуск только при наличии конфига

Без локального файла `~/.config/rclone/conf.d/sf.conf` rclone не запускается:
Linux проверяет наличие обычного файла через `ExecCondition`, macOS выполняет
такую же проверку перед запуском команды и спокойно завершается при его отсутствии.
Повторных попыток из-за отсутствующего файла нет. Пустой или неверно настроенный
конфиг считается существующим файлом: ошибки подключения будут видны в журнале.
Появление файла само по себе не запускает службу. После настройки запустите её
вручную или войдите в систему заново.

## macOS

Strap включает LaunchAgent и загружает его, если он ещё не загружен.
После настройки remote можно проверить состояние или установить службу вручную:

```sh
launchctl enable "gui/$(id -u)/local.rclone.sf"
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/local.rclone.sf.plist
launchctl print "gui/$(id -u)/local.rclone.sf"
```

LaunchAgent запускается после входа, включая вход после перезагрузки. Если служба
уже загружена, перед повторным `bootstrap` выполните `bootout` из команды ниже.
Если агент уже загружен и ранее пропустил запуск из-за отсутствия конфига:

```sh
launchctl kickstart "gui/$(id -u)/local.rclone.sf"
```

При ошибке rclone launchd повторяет запуск с паузой 30 секунд; после штатного
завершения процесс остаётся остановленным.
Журнал: `~/Library/Logs/rclone-personal-seafile.log`.

Остановить и выключить автозапуск:

```sh
launchctl disable "gui/$(id -u)/local.rclone.sf"
launchctl bootout "gui/$(id -u)/local.rclone.sf"
```

Если macOS запрашивает разрешение macFUSE, завершите настройку по
[инструкции macFUSE](https://github.com/macfuse/macfuse/wiki/Getting-Started).

## Linux с systemd 243 и новее

Strap выполняет `daemon-reload` и `enable --now`. Для ручной установки и проверки:

```sh
systemctl --user daemon-reload
systemctl --user enable --now rclone-sf.service
systemctl --user status rclone-sf.service
journalctl --user -u rclone-sf.service -f
```

Служба запускается после входа пользователя, включая вход после перезагрузки.
Для запуска до входа можно локально включить `loginctl enable-linger "$USER"`,
если домашняя папка доступна на этом этапе.

Остановить и выключить автозапуск:

```sh
systemctl --user disable --now rclone-sf.service
```

После аварийного завершения процесса FUSE может оставить отключённый маунт.
В таком случае остановите службу, снимите его через `fusermount3 -uz ~/Seafile`
(`fusermount` для FUSE 2) и снова запустите службу.

## Общие параметры

Службы создают `~/Seafile`, включают VFS-кеш с целевым пределом 10 ГиБ и
повторяют запуск при ошибках с паузой 30 секунд. Кеш на macOS находится
в `~/Library/Caches/rclone-personal-seafile`, на Linux — в
`~/.cache/rclone-personal-seafile`. Открытые файлы и ожидающие загрузки изменения
могут временно превышать предел. Перед остановкой дождитесь отправки изменений.

Штатный rclone выполняет маунт; дополнительных обёрток и файлов профилей нет.
Локальные настройки и данные сохраняются при повторном bootstrap. Отключение
сети или сон могут временно сделать удалённые файлы недоступными.
