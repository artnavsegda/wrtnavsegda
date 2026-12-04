# Общее для пакетов Halo (halo, halo-preview, halo-pronto) и его модулей (halo-mod-*):
# подключается в их Makefile после rules.mk и fw-version.mk, до package.mk.
#
# Исходник — один репозиторий (donyx): halo и модули — ветка split (прод-протокол horizont,
# один коммит; модули собираются под общий рантайм Svelte и @halo/ui именно этой сборки Halo),
# halo-pronto — ветка pronto (протокол horizon-uc) со своими HALO_BRANCH/HALO_PINNED,
# заданными до include.
# Какой коммит:
#   HALO_COMMIT=<хеш> make …   — этот;
#   сборка прошивки (FW_MAJOR) — закреплённый HALO_PINNED (воспроизводимость; новый — здесь);
#   иначе                      — последний коммит ветки HALO_BRANCH (split) на сервере
#                                (git ls-remote при каждом разборе Makefile). Хеш входит в имя
#                                архива в dl/: новый коммит — SDK сам скачивает новый архив
#                                (с PKG_SOURCE_VERSION:=split архив в dl/ не обновлялся бы);
#                                нет доступа к серверу — HALO_PINNED с предупреждением.
# Отладка: собрать из рабочей копии вместо коммита — HALO_SRC=<каталог donyx> make …
# (USE_SOURCE_DIR в командной строке подменил бы исходники и всем зависимостям)

PKG_SOURCE_PROTO:=git
PKG_SOURCE_URL:=git@github.com:artnavsegda/donyx.git
# пакет может задать свои пин и ветку до include (halo-pronto: ветка pronto)
HALO_PINNED?=12f3f2f316bddbc0b8da26e8704b1338b1b777a0
HALO_BRANCH?=split
ifeq ($(HALO_COMMIT),)
  ifneq ($(FW_MAJOR)$(HALO_SRC),)
    HALO_COMMIT:=$(HALO_PINNED)
  else
    HALO_COMMIT:=$(shell git ls-remote $(PKG_SOURCE_URL) refs/heads/$(HALO_BRANCH) 2>/dev/null | cut -f1)
    ifeq ($(HALO_COMMIT),)
      $(warning halo.mk: no access to $(PKG_SOURCE_URL) ($(HALO_BRANCH)), using the pinned commit $(HALO_PINNED))
      HALO_COMMIT:=$(HALO_PINNED)
    else
      HALO_LATEST:=1
    endif
  endif
endif

PKG_VERSION:=$(if $(FW_MAJOR),$(FW_MAJOR).$(FW_MINOR),0.1)
# номер выпуска: в сборке прошивки — calc_pkg_release; из рабочей копии (HALO_SRC) или из
# последнего коммита ветки — время сборки UTC (ГГММДДччмм), иначе opkg считает новую сборку
# той же версией и opkg upgrade (и обновления в halo-mod-software) её не видят; HALO_RELEASE —
# задать явно (один на всю сборку: router.sh ipk ставит его сам); иначе — 1
ifneq ($(HALO_SRC)$(HALO_LATEST),)
  ifeq ($(HALO_RELEASE),)
    HALO_RELEASE:=$(shell date -u +%y%m%d%H%M)
  endif
endif
PKG_RELEASE:=$(if $(FW_MAJOR),$(call calc_pkg_release,$(CURDIR),OSS),$(or $(HALO_RELEASE),1))

PKG_SOURCE_SUBDIR:=$(PKG_NAME)-$(PKG_VERSION)
PKG_SOURCE_VERSION:=$(HALO_COMMIT)
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)-$(PKG_SOURCE_VERSION).tar.gz
# PKG_MIRROR_HASH не задаём: с ним OpenWrt сначала ищет наш тарбол на
# зеркалах (sources.openwrt.org и т.п.) и теряет минуты на 404; исходник — git.

ifneq ($(HALO_SRC),)
  USE_SOURCE_DIR:=$(HALO_SRC)
endif

PKG_MAINTAINER:=iRZ Electronics <irz.net>

# общий рантайм Halo и модулей: Svelte этой версии (как в package.json donyx, проверяется при
# сборке). halo и halo-preview дают виртуальный пакет halo-svelte-<версия> (PROVIDES), модуль
# зависит от него (EXTRA_DEPENDS) — ставится на любой из двух вариантов Halo
HALO_SVELTE:=5.57.3
# версия рантайма Halo для модулей: halo и halo-preview дают halo-runtime-<N>, модуль зависит от
# него. Поднимать, когда модуль, собранный под новый рантайм, не заработает на прежнем Halo:
# новая общая библиотека (LIB_ENTRIES в runtime.shared.ts donyx), несовместимое изменение
# @halo/ui. 2 — общий @tanstack/svelte-table в рантайме (runtime/tanstack-svelte-table.js);
# 3 — и bits-ui (runtime/bits-ui.js); 4 — точки входа Svelte собраны в один
# runtime/svelte.js; 5 — 4 отозван (derived/get выпали из-за неоднозначных export *),
# svelte/internal/client и svelte/store снова отдельными файлами; 6 — bits-ui и
# @tanstack/svelte-table в одном libs.js, общий чанк один, css рантайма не ставится
HALO_RUNTIME:=6

# зависимости node: общие (Svelte, Vite) и, если у модуля свой package.json, — его библиотеки
define Halo/Npm
	cd $(PKG_BUILD_DIR) && npm ci --no-audit --no-fund
	test "$$$$(node -p "require('$(PKG_BUILD_DIR)/node_modules/svelte/package.json').version")" = "$(HALO_SVELTE)"
endef

# бренд выбирается при сборке (режим Vite): в сборку попадает только его оформление,
# check-brand.mjs проверяет, что от другого бренда ничего не осталось
HALO_BRAND:=$(if $(filter 1,$(DONYX)),donyx,irz)

# сборка Vite: сжатые *.js.gz/*.css.gz — под исходными именами (lighttpd отдаёт .js/.css
# с Content-Encoding: gzip, шаблон halo), прочие сжатые — обратно
define Halo/Build
	cd $(PKG_BUILD_DIR) && npx vite build --mode $(HALO_BRAND) --base $(2) --outDir $(1) --emptyOutDir
	# рантайм: Halo импортирует Svelte из ./runtime/ (относительно своих assets/)
	cd $(PKG_BUILD_DIR) && npx vite build -c vite.runtime.config.ts --mode $(HALO_BRAND) --outDir $(1)/runtime --emptyOutDir
	# проверка бренда — только в исходнике с раздельной сборкой (ветка split donyx)
	cd $(PKG_BUILD_DIR) && if [ -f scripts/check-brand.mjs ]; then node scripts/check-brand.mjs $(HALO_BRAND) $(1); fi
	cd $(1) && for f in $$$$(find . -name '*.gz'); do \
		b=$$$${f%.gz}; \
		case "$$$$b" in *.js|*.css) mv "$$$$f" "$$$$b" ;; *) gunzip -f "$$$$f" ;; esac; \
	done
	# файлы меньше порога сжатия Vite (1 КБ: svelte.js рантайма и т. п.) остались несжатыми,
	# а lighttpd отдаёт все .js/.css с Content-Encoding: gzip — сжать и их
	cd $(1) && for f in $$$$(find . -name '*.js' -o -name '*.css'); do \
		gzip -t "$$$$f" 2>/dev/null || { gzip -9 -n -c "$$$$f" > "$$$$f.tmp" && mv "$$$$f.tmp" "$$$$f"; }; \
	done
endef

# общее вариантов Halo: каталоги модулей, утилита манифеста, настройки веб-сервера модулей;
# $(2) — каталог пакета с openwrt/ и files/ (у halo-pronto общие файлы лежат в ../halo)
define Halo/InstallCommon
	$(INSTALL_DIR) $(1)/usr/share/halo/modules/dashboard $(1)/usr/share/halo/script
	$(INSTALL_DIR) $(1)/usr/libexec
	$(INSTALL_BIN) $(2)/openwrt/usr/libexec/halo-modules $(1)/usr/libexec/
	$(INSTALL_DIR) $(1)/etc/lighttpd/halo.d
	$(INSTALL_DATA) $(2)/files/halo.d/00-halo.conf $(1)/etc/lighttpd/halo.d/
endef

# сборка модуля modules/<каталог>: *.js.gz/*.css.gz — под исходными именами (lighttpd Halo
# отдаёт .js/.css с Content-Encoding: gzip)
define Halo/ModuleCompile
	$(call Halo/Npm)
	if [ -f $(PKG_BUILD_DIR)/modules/$(1)/package.json ]; then \
		cd $(PKG_BUILD_DIR)/modules/$(1) && npm ci --no-audit --no-fund; \
	fi
	cd $(PKG_BUILD_DIR) && npx vite build -c modules/$(1)/vite.config.ts
	cd $(PKG_BUILD_DIR)/modules/$(1)/dist && for f in $$$$(find . -name '*.gz'); do \
		mv "$$$$f" "$$$${f%.gz}"; \
	done
endef

# модуль Halo: от Halo — только рантайм нужной версии (halo или halo-preview)
define Halo/ModuleDefault
	SECTION:=custom
	CATEGORY:=irzOS
	PKGARCH:=all
	EXTRA_DEPENDS:=halo-svelte-$(HALO_SVELTE), halo-runtime-$(HALO_RUNTIME)
endef

# манифест модулей и (в варианте рядом с aurora) ссылки на CGI модулей — после установки и
# удаления любого модуля
define Halo/Modules
[ -f "$${IPKG_INSTROOT}/usr/libexec/halo-modules" ] && sh "$${IPKG_INSTROOT}/usr/libexec/halo-modules"
endef

# horizont перечитывает дерево схем (пункт меню схема-модуля появляется и пропадает вместе с
# пакетом): reload:all прод-horizont новые файлы схем не загружает, нужен сброс — @reset по
# внутреннему протоколу 127.0.0.1:65500. Код — прямо в скрипте: в postrm файлов модуля уже нет
define Halo/ResetSchemas
[ -n "$${IPKG_INSTROOT}" ] || ucode -e 'import * as socket from "socket"; import {pack} from "struct"; let s = socket.connect("127.0.0.1", 65500, {family: socket.AF_INET, socktype: socket.SOCK_STREAM}); if (s) { let r = sprintf("%J", {type: "@reset", path: "/", user: "root", data: {}}); s.setopt(socket.SOL_SOCKET, socket.SO_RCVTIMEO, {sec: 10, usec: 0}); s.send(pack("<L", length(r)) + r); s.recv(4); s.close(); }' 2>/dev/null
endef

# настройки веб-сервера от модулей: /etc/lighttpd/halo.d/*.conf (его подключают шаблоны
# lighttpd halo и — строкой, которую ставит halo-modules, — aurora); после них — перезапуск
define Halo/RestartWeb
[ -n "$${IPKG_INSTROOT}" ] || /etc/init.d/lighttpd restart
endef
