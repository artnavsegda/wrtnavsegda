# ipk farm

Сборка пакетов фида `halo`/`donyx` и публикация opkg-репозитория. Живёт в этом
репозитории рядом с фидами; когда заматереет — переедет в свой git.

## Модель

- **flavor** — бренд: `irz` (irzOS, фид `/opkg/halo`) и `donyx` (dnxOS, `/opkg/donyx`).
  Это параметр сборки `DONYX=1` и набор пакетов, **не ветка**.
- **platform** — arch/SDK: `r2` (mipsel), `r50` (arm), `irm` (aarch64); `wrs`/`x86`
  добавляются из UI (`/platform/new`) или `provision`.
- Пакеты фида — `all`, поэтому сборка идёт **один раз на flavor**, на SDK его
  основной платформы (`sdk_platform`). Платформа нужна для arch-гейта,
  arch-extras и opkg-конфига.
- Источник упаковки один — этот репозиторий (`wrtnavsegda/master`). Исходники
  пакетов (`donyx/split`, `donyx/pronto`, `horizon-uc`, `aurora`) лежат в своих
  репозиториях и тянутся OpenWrt при сборке; `farm pull` их не трогает.
- Адрес фермы для opkg-конфигов — `farm_base = "auto"`: определяется локальный
  IPv4 (или `FARM_HOST`), порт 80 (или `FARM_BASE_PORT`).
- Buildbot — только `DEVELOP`. Номер сборки (и пути к `ipk/`) меняются каждую
  ночь, поэтому opkg-конфиг привязан к номеру.

## Команды

```sh
python3 farm/main.py status                 # платформы, последние сборки/публикации
python3 farm/main.py pull                   # git fetch + ff-only для упаковки
python3 farm/main.py config --flavor irz --platform r50 --variant dist
python3 farm/main.py config --flavor irz --platform r50 --variant custom --out /tmp/customfeeds.conf
python3 farm/main.py build --flavor irz --dry-run          # показать команды
python3 farm/main.py build --flavor irz                    # собрать и опубликовать
python3 farm/main.py build --flavor irz --only halo-mod-software
python3 farm/main.py build --flavor donyx                  # собрать и опубликовать
python3 farm/main.py build --flavor irz --no-publish       # только собрать
python3 farm/main.py publish --build 12
python3 farm/main.py collect --flavor irz --release 2611261403 --build 1 --ref <коммит>
python3 farm/main.py logs --build 12
python3 farm/main.py provision --name wrs --source archive --target ramips/mt7621
python3 farm/main.py serve --host 0.0.0.0 --port 8099
```

`--platform` по умолчанию — `sdk_platform` flavor'а. `--release` задаёт номер
выпуска (`HALO_RELEASE`), иначе UTC `ГГММДДччмм`. `--allow-dirty` разрешает
собирать из грязной рабочей копии (в манифест всё равно попадёт HEAD).
`--only` в CLI принимает **каталоги**, а не имена пакетов. `provision` скачивает
готовый SDK или собирает его из Git-ветки и регистрирует платформу; из UI это
делается в фоне, лог — `ops/<имя>-provision.log`.

## Что делает build

1. `preflight`: SDK на месте, `scripts/feeds` есть, рабочая копия чистая.
2. Пишет `feeds.conf` в SDK из `farm/feeds/<platform>.conf`
   (`@REPO@`, `@IRZ_LOCAL@` + `src-link halo`). Руками не правится.
3. Фиксирует `HEAD`, `HALO_PINNED`/`HALO_BRANCH`, номер сборки buildbot.
4. `feeds update/install`, затем `make package/feeds/halo/<dir>/{clean,compile} V=s`
   по списку `scripts/feed-packages*` (или `--only`), **по одному каталогу за раз**.
5. Собирает ipk, читает control, проверяет гейты: arch (`all` / платформа),
   дубликаты имён.
6. Пишет артефакты в `~/.local/state/ipk-farm/builds/<id>/`:
   `manifest.json`, `ipk/`, `logs/`, `build.log`; состояние — `state.db`.

В манифест для каждого пакета пишутся ветка и **реально собранный коммит**:
голова ветки, полученная `git ls-remote` (пин — только fallback).

## Устаревание пакетов

UI помечает пакет «устарело», если его надо пересобрать:

- голова ветки источника (`split`, `pronto`, `main`, `vue3`) отличается от
  коммита, записанного в последней успешной сборке этого пакета;
- в каталоге пакета есть коммиты после `repo_head` той сборки (учитываются и
  общие include, например `halo.mk`);
- если у flavor нет своих сборок, сравнение идёт с последней сборкой другого
  flavor: исходный код общий, отличается бренд.

Головы веток кэшируются на 60 с; если сервер недоступен — «устарело» не
ставится. Кнопка «обновить всё» сбрасывает кэш, перезапрашивает головы и
обновляет bare-кэши истории.

## Публикация

- merge с текущим фидом: новые пакеты заменяют свои прошлые версии, остальные
  не трогаются;
- версии обязаны расти (сравнение в духе opkg), иначе публикация отклоняется;
- индекс пересобирается `ipkg-make-index.sh` по содержимому каталога, затем
  `usign -S` и проверка `usign -V`;
- `Packages`, `Packages.gz`, `Packages.sig` подменяются атомарно;
- публикация одна на всю сборку: если упал любой пакет, фид не меняется;
- запись в `publishes`, сборка помечается опубликованной.

Ключ и подпись — только на ферме (`sign_key` в `farm.toml`), в UI/логи не попадают.

## Веб-интерфейс

```sh
python3 farm/main.py serve --host 127.0.0.1 --port 8099
# на ферме, чтобы открыть с рабочей машины:
python3 farm/main.py serve --host 0.0.0.0 --port 8099
```

Главная: платформы и флейворы, пакеты опубликованного фида со статусом,
апстрим и история коммитов выбранного пакета, opkg-конфиг (dist/custom),
история сборок.

Действия:

- «обновить всё» — `git pull`, свежие головы веток, кэши, пересчёт статусов;
- «Собрать» в строке, чекбоксы и «Собрать · N», «Собрать все»;
- «Собрать изменённые · N» — все устаревшие пакеты;
- «Лог сборки» — общий живой лог; «лог» в строке — лог каталога пакета;
- «Остановить сборку»;
- `/platform/<имя>` — параметры, `.config`, фиды, поиск/установка пакетов SDK,
  удаление платформы;
- `/platform/new` — SDK из готового архива или из Git-ветки, с логом подготовки;
- `/build/<id>` — манифест, список пакетов и живой лог.

Долгие операции идут фоновыми процессами, лог обновляется каждые 2 с. Сборка и
публикация защищены `flock` на flavor/фид.

Сервер без авторизации — рассчитан на локальную сеть; наружу выставлять
только через nginx с basic-auth.

## Где что лежит

```
farm/
  farm.toml        конфиг: flavors, platforms, пути
  feeds/*.conf     шаблоны feeds.conf по платформам
  config.py        загрузка/валидация конфига, farm_base auto
  buildbot.py      манифест buildbot, последняя сборка
  opkgcfg.py       distfeeds.conf / customfeeds.conf
  build.py         сборка, манифест, гейты, source-коммиты
  publish.py       публикация, индекс, подпись
  ipk.py           разбор ipk, сравнение версий
  state.py         SQLite: сборки, пакеты, публикации, pull
  sources.py       ветки/пины, головы веток, изменения репозитория
  repos.py         bare-кэши истории пакетов
  provision.py     подготовка SDK (архив или Git) и добавление платформы
  cli.py           команды
  web.py           HTTP API + статика
  static/          index/app, platform, new, build, style
  tests/           unit-тесты (stdlib unittest)
  ui-tests/        Playwright
  AGENTS.md        краткая памятка для агентов
```

## Проверки

Юнит-тесты (stdlib unittest):

```sh
python3 -m unittest discover -s farm/tests -t . -v
```

Покрыто: конфиг и merge overrides, `farm_base` auto, buildbot-манифест,
генерация distfeeds/customfeeds, разбор ipk (tar.gz и старый ar), версии,
состояние SQLite, публикация (индекс, дубликаты, откат версий), источники и
план сборки, устаревание, удаление платформы, CLI.

UI-тесты (Playwright, живой интерфейс) — `farm/ui-tests/README.md`, 18 тестов.

## Пока не сделано

- проверка зависимостей через `opkg simulate` в чистом rootfs;
- сборка образов прошивки из UI (кнопка есть, но требует `image_tree`);
- авто-опрос buildbot по таймеру, systemd-юнит для `serve`;
- отслеживание движения ветки при недоступном сервере (сейчас «устарело» не
  ставится, чтобы не врать).
