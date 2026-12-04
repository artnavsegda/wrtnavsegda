# ipk farm — памятка для агентов

Короткая инструкция по эксплуатации фермы. Человеческое описание — `README.md`,
модель фидов — `../docs/donyx-feed.md`.

## Где что

- хост: `art@192.168.246.153`
- репозиторий: `~/Coding/wrtnavsegda`, ветка `master`, ферма в `farm/`
- UI: `http://192.168.246.153:8099` (без авторизации, рассчитан на локальную сеть)
- состояние: `~/.local/state/ipk-farm/` — `state.db`, `builds/`, `git/`, `locks/`, `ops/`
- лог веб-сервера: `~/logs/farm-web.log`
- opkg-фиды: `/var/www/html/opkg/{halo,donyx}` (nginx, порт 80)

## Веб-сервер

Запуск и перезапуск (перезапуск нужен после правок Python; статику сервер
читает с диска, ей достаточно reload страницы):

```sh
cd ~/Coding/wrtnavsegda
lsof -ti tcp:8099 | xargs -r kill
sleep 0.5
nohup python3 farm/main.py serve --host 0.0.0.0 --port 8099 > ~/logs/farm-web.log 2>&1 &
```

Проверка:

```sh
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8099/
```

`farm/main.py build` — отдельные процессы; перезапуск веб-сервера их не убивает.

## Конфиг

- `farm/farm.toml` — flavors, платформы, пути, `farm_base`, `jobs`.
- `farm/platforms.local.toml` — правки платформ из UI поверх `farm.toml`
  (создаётся/чистится страницей платформы, можно удалять вручную).
- `FARM_*` в окружении переопределяют поля (`FARM_REPO`, `FARM_STATE_DIR`,
  `FARM_PUBLISH_ROOT`, `FARM_FARM_BASE`, `FARM_HOST`, `FARM_BASE_PORT`, `FARM_JOBS`).
- `farm_base = "auto"` — адрес фермы для opkg-конфигов определяется сам:
  `FARM_HOST` → адрес исходящего интерфейса → адреса хоста; порт 80, меняется
  `FARM_BASE_PORT`. Явный URL или `FARM_FARM_BASE` важнее auto.

## CLI

```sh
python3 farm/main.py status
python3 farm/main.py pull
python3 farm/main.py config --flavor irz --platform r50 --variant dist
python3 farm/main.py build --flavor irz --dry-run
python3 farm/main.py build --flavor irz
python3 farm/main.py build --flavor irz --only halo halo-mod-software
python3 farm/main.py build --flavor irz --no-publish
python3 farm/main.py publish --build 12
python3 farm/main.py collect --flavor irz --release 2612041016 --build 12 --ref <коммит>
python3 farm/main.py logs --build 12
python3 farm/main.py provision --name wrs --source archive --target ramips/mt7621
```

- `build` по умолчанию **публикует**; `--no-publish` — только собрать.
- `--only` в CLI принимает **каталоги** (`halo`, `halo-pronto`), а не имена
  пакетов; несколько пакетов из одного каталога собираются одним `make`.
- `--platform` по умолчанию — `sdk_platform` flavor'а.
- `--release` — номер выпуска, иначе UTC `ГГММДДччмм`.
- `--allow-dirty` — сборка из грязной копии (в манифест всё равно идёт HEAD).
- `provision` скачивает готовый SDK или собирает его из Git-ветки и добавляет
  платформу; из UI запускается в фоне, лог — `ops/<имя>-provision.log`.

## Что важно знать о сборке

- Пакеты фида — `all`, сборка идёт один раз на flavor на SDK его `sdk_platform`.
- Каталоги собираются **последовательно**; внутри каталога `make` сам собирает
  зависимости (`horizon-uc`, `zenith-uc` и т.п.).
- Прогресс и «собирается» считаются **по каталогу**: `halo` и `halo-preview`
  делят каталог `halo/`, поэтому статус и лог у них общие.
- Логи: `builds/<id>/build.log` — общий ход сборки; `builds/<id>/logs/<dir>.log`
  — лог конкретного каталога.
- Публикация одна на всю сборку, после всех пакетов: копирование ipk, удаление
  старых версий этих пакетов, один `ipkg-make-index.sh`, `Packages.gz`, `usign`.
  Если упал любой пакет — публикации нет вообще.
- Версии обязаны расти; откат отклоняется.

## Устаревание пакетов

- Источник — ветка в Makefile (`split`, `pronto`, `main`, `vue3`). Ферма берёт
  **голову ветки** через `git ls-remote` (кэш 60 с), пин — только fallback для
  пакетов без ветки.
- Сравнение идёт с последней успешной сборкой, где пакет реально был (для
  точечных сборок — разные сборки). Если у flavor нет своих сборок, берётся
  сборка другого flavor: исходный код общий.
- Дополнительно учитываются изменения файлов в каталоге пакета между `repo_head`
  той сборки и текущим `HEAD`, включая общие include (`halo.mk`).
- Если удалённый сервер недоступен, «устарело» не ставится (лучше молчать, чем
  врать).
- Кнопка «обновить всё» делает `git pull`, сбрасывает кэш голов, обновляет
  bare-кэши и пересчитывает статусы.

## UI

- главная: платформы/флейворы, пакеты, апстрим, opkg-конфиг, история сборок;
- «Собрать» в строке, чекбоксы и «Собрать · N», «Собрать все», «Собрать
  изменённые · N»;
- «Лог сборки» рядом с «Остановить сборку» — общий лог; «лог» в строке пакета —
  лог каталога;
- `/platform/<имя>` — параметры, `.config`, фиды, поиск/установка пакетов SDK,
  удаление платформы;
- `/platform/new` — SDK из архива или Git, с логом подготовки;
- `/build/<id>` — манифест, пакеты, живой лог.

## Тесты

```sh
python3 -m unittest discover -s farm/tests -t .
```

Playwright (живой UI; сборка/публикация подменяются route'ами):

```sh
cd farm/ui-tests
ssh -f -N -o ExitOnForwardFailure=yes -L 18099:127.0.0.1:8099 art@192.168.246.153
FARM_URL=http://127.0.0.1:18099 npx playwright test
```

Туннель и тесты запускать одной командой, иначе туннель умрёт вместе с shell.

## Правила работы

- Не публиковать вручную мимо `publish` и не трогать ключ подписи.
- Не собирать на грязной рабочей копии без `--allow-dirty`.
- Не запускать полный `build` без необходимости: сначала `--only` или
  «Собрать изменённые».
- Не выставлять `serve` наружу без nginx + basic-auth.
- После правок Python: тесты, коммит, push, `git pull` на ферме, перезапуск.
- Секреты (`.env`, ключи) не выводить и не коммитить.
