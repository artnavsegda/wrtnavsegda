include $(TOPDIR)/rules.mk
-include ../fw-version.mk

# Веб-интерфейс Aurora (Vue 3 + Vite + модули) для прод-прошивки (irzOS 1.2, horizont) —
# локальный вариант корпоративного aurora-фида (irzos-feeds/aurora): Vue 2 → Vue 3,
# webpack → Vite. Отличия от корпоративного: сборка — npm run build и build:runtime
# (dist/; gzip — postbuild для основного build и отдельно для runtime), icons.js — в
# репозитории (с import Iconify), пересобирать не нужно. Сборка из рабочей копии:
# AURORA_SRC=<каталог aurora> make …; иначе — последний коммит ветки vue3-mod
# (AURORA_PINNED — для сборки прошивки и fallback).
PKG_NAME:=aurora
# Вне сборки прошивки — версия выше продовой (0.1 dev / 1.2 release) и прежнего
# локального 1.3, чтобы opkg апгрейдил установленный aurora (Vue 2, 0.1-r11)
# на этот (Vue 3 + модули), а не считал даунгрейдом
PKG_VERSION:=$(if $(FW_MAJOR),$(FW_MAJOR).$(FW_MINOR),2.0)

PKG_SOURCE_PROTO:=git
PKG_SOURCE_URL:=git@gitlab.radiofid.ru:Routers/Developing/zos/aurora.git
PKG_SOURCE_SUBDIR:=$(PKG_NAME)-$(PKG_VERSION)

# Какой коммит:
#   AURORA_COMMIT=<хеш> make …   — этот;
#   сборка прошивки (FW_MAJOR)   — закреплённый AURORA_PINNED (воспроизводимость);
#   иначе                        — последний коммит ветки AURORA_BRANCH (vue3-mod) на сервере
#                                  (git ls-remote при разборе Makefile). Нет доступа к
#                                  серверу — AURORA_PINNED с предупреждением.
# Локальный фид: каждая сборка из ветки получает номер выпуска по времени, поэтому
# opkg видит новую сборку (PKG_VERSION 2.0 выше продовой 0.1/1.3 — установленный Vue 2
# обновляется, а не считается даунгрейдом).
AURORA_PINNED:=2ea3ae6fd8aff786fa1f365fd79e1ecd41c2442c
AURORA_BRANCH?=vue3-mod
ifeq ($(AURORA_COMMIT),)
  ifneq ($(FW_MAJOR)$(AURORA_SRC),)
    AURORA_COMMIT:=$(AURORA_PINNED)
  else
    AURORA_COMMIT:=$(shell git ls-remote $(PKG_SOURCE_URL) refs/heads/$(AURORA_BRANCH) 2>/dev/null | cut -f1)
    ifeq ($(AURORA_COMMIT),)
      $(warning aurora: no access to $(PKG_SOURCE_URL) ($(AURORA_BRANCH)), using the pinned commit $(AURORA_PINNED))
      AURORA_COMMIT:=$(AURORA_PINNED)
    else
      AURORA_LATEST:=1
    endif
  endif
endif

# номер выпуска: в сборке прошивки — calc_pkg_release; из рабочей копии (AURORA_SRC)
# или из последнего коммита ветки — время сборки UTC, иначе opkg не увидит пересобранный
# пакет как новый; из закреплённого коммита вне прошивки — 1
ifneq ($(AURORA_SRC)$(AURORA_LATEST),)
  ifeq ($(AURORA_RELEASE),)
    AURORA_RELEASE:=$(shell date -u +%y%m%d%H%M)
  endif
endif
PKG_RELEASE:=$(if $(FW_MAJOR),$(call calc_pkg_release,$(CURDIR),OSS),$(or $(AURORA_RELEASE),1))

PKG_SOURCE_VERSION:=$(AURORA_COMMIT)
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)-$(PKG_SOURCE_VERSION).tar.gz
# PKG_MIRROR_HASH не задаём: с ним OpenWrt сначала ищет наш тарбол на
# зеркалах (sources.openwrt.org и т.п.) и теряет минуты на 404; исходник — git.

ifneq ($(AURORA_SRC),)
  USE_SOURCE_DIR:=$(AURORA_SRC)
endif

PKG_MAINTAINER:=iRZ Electronics <irz.net>

include $(INCLUDE_DIR)/package.mk

define Package/$(PKG_NAME)
	SECTION:=custom
	CATEGORY:=irzOS
	PKGARCH:=all
	TITLE:=irzOS web interface (Aurora, Vue 3 + modules)
	DEPENDS:= \
		+@LIGHTTPD_SSL \
		+lighttpd \
		+lighttpd-mod-cgi \
		+!LINUX_4_14:lighttpd-mod-openssl \
		+lighttpd-mod-redirect \
		+lighttpd-mod-setenv
endef

# файлы веб-сервера — conffiles: установка/обновление пакета не затирает
# настройки текущей прошивки (их шаблон может быть новее этого каталога)
define Package/$(PKG_NAME)/conffiles
/etc/board.d/99-lighttpd
/etc/init.d/lighttpd
/etc/lighttpd/envs.sh
/etc/lighttpd/template.conf
/etc/ssl/https-tls.cnf
endef

define Package/$(PKG_NAME)/config
	select PACKAGE_horizont
endef

define Package/$(PKG_NAME)/description
	WEB (Vue 3, modules)
endef

define Build/Compile

ifeq ($(DONYX), 1)
	$(RM) $(PKG_BUILD_DIR)/src/css/*
	$(RM) $(PKG_BUILD_DIR)/src/assets/logo.svg
	$(RM) $(PKG_BUILD_DIR)/src/components/graphs/color.js
	$(RM) $(PKG_BUILD_DIR)/public/favicon*
	$(CP) $(PKG_BUILD_DIR)/donyx/src/* $(PKG_BUILD_DIR)/src/
	$(CP) $(PKG_BUILD_DIR)/donyx/public/favicon.png $(PKG_BUILD_DIR)/public/
	# donyx index.html (webpack) в Vite: корневой index.html с брендом donyx
	sed -e 's|/favicon.ico|/favicon.png|' -e 's|iRZ Control|Donyx - Control Panel|g' \
		$(PKG_BUILD_DIR)/index.html > $(PKG_BUILD_DIR)/index.html.tmp
	mv $(PKG_BUILD_DIR)/index.html.tmp $(PKG_BUILD_DIR)/index.html
endif
	# npm install, как прод-build.sh: package-lock.json не всегда в согласии с package.json;
	# build:runtime — общий runtime для dashboard-модулей (/usr/share/aurora/runtime/vue.js)
	cd $(PKG_BUILD_DIR) && npm install --no-audit --no-fund
	cd $(PKG_BUILD_DIR) && npm run build && npm run build:runtime
	# JS модулей — отдельные пакеты aurora-mod-*; собираются из этого же исходника
	cd $(PKG_BUILD_DIR) && npm run build:dash-load-module && npm run build:firmware-module
	# lighttpd отдаёт все .js/.css с Content-Encoding: gzip; postbuild сжал только
	# основной build, поэтому runtime и бандлы модулей сжимаем здесь
	cd $(PKG_BUILD_DIR) && for f in \
		dist/runtime/*.js dist/runtime/*.css \
		modules/dash-load/dist/*.js modules/dash-load/dist/*.css \
		modules/firmware/dist/*.js modules/firmware/dist/*.css; do \
		[ -f "$$$$f" ] || continue; \
		gzip -t "$$$$f" 2>/dev/null || { gzip -9 -n -c "$$$$f" > "$$$$f.tmp" && mv "$$$$f.tmp" "$$$$f"; }; \
	done
endef

define Package/$(PKG_NAME)/install
	$(CP) ./openwrt/* $(1)/
	$(INSTALL_DIR) $(1)/usr/share/aurora
	$(LN) -sf /usr/share/horizont/schema $(1)/usr/share/aurora/schema
	$(CP) $(PKG_BUILD_DIR)/dist/* $(1)/usr/share/aurora/

	$(INSTALL_DIR) $(1)/etc/ssl/
ifeq ($(DONYX), 1)
	$(CP) ./ssl/ssl-config-dnx $(1)/etc/ssl/https-tls.cnf
else
	$(CP) ./ssl/ssl-config-irz $(1)/etc/ssl/https-tls.cnf
endif

	$(INSTALL_DIR) $(1)/usr/share/aurora/script
	$(LN) -sf /usr/share/horizont/script/auth        $(1)/usr/share/aurora/script/
	$(LN) -sf /usr/share/horizont/script/logout      $(1)/usr/share/aurora/script/
	$(LN) -sf /usr/share/horizont/script/board       $(1)/usr/share/aurora/script/
	$(LN) -sf /usr/share/horizont/script/dashboard   $(1)/usr/share/aurora/script/
	$(LN) -sf /usr/share/horizont/script/dashboard.d $(1)/usr/share/aurora/script/
	$(LN) -sf /usr/share/horizont/script/upload      $(1)/usr/share/aurora/script/
	$(LN) -sf /usr/share/horizont/script/wrapper     $(1)/usr/share/aurora/script/
endef

# restart падает, если lighttpd ещё не зарегистрирован в ubus (ubus call service
# delete ... Not found) и оставляет службу остановленной; start идемпотентен.
define Package/$(PKG_NAME)/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
/etc/init.d/lighttpd enable
/etc/init.d/lighttpd start
exit 0
endef

# Dashboard-модуль load: JS, манифест, раздел сводки и CGI истории. Метрики —
# из irzos-metrics (базовая метрика load уже входит в него).
define Package/aurora-mod-dash-load
	SECTION:=custom
	CATEGORY:=irzOS
	PKGARCH:=all
	TITLE:=Aurora dashboard module: load
	DEPENDS:=+aurora +irzos-metrics-backend
endef

define Package/aurora-mod-dash-load/description
	CPU/RAM/load average charts with hour and day history for Aurora
endef

define Package/aurora-mod-dash-load/install
	$(INSTALL_DIR) $(1)/usr/share/aurora/modules/dashboard/load
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/modules/dash-load/dist/index.js $(1)/usr/share/aurora/modules/dashboard/load/
	echo '{"load":"load/index.js"}' > $(1)/usr/share/aurora/modules/dashboard/manifest.json
	$(INSTALL_DIR) $(1)/usr/share/horizont/script/dashboard.d
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/modules/dash-load/backend/dashboard.d/0160-load.uc $(1)/usr/share/horizont/script/dashboard.d/
	$(INSTALL_DIR) $(1)/usr/share/aurora/script/metrics
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/modules/dash-load/backend/script/metrics/history $(1)/usr/share/aurora/script/metrics/
endef

# Страница обновления прошивки: JS-модуль схемы, схема /system/firmware и CGI
# firmware/info + firmware/buildbot. Схему подхватывает horizont после перезапуска.
define Package/aurora-mod-firmware
	SECTION:=custom
	CATEGORY:=irzOS
	PKGARCH:=all
	TITLE:=Aurora module: firmware upgrade
	DEPENDS:=+aurora
endef

define Package/aurora-mod-firmware/description
	Firmware upgrade page and build-farm catalog for Aurora
endef

define Package/aurora-mod-firmware/install
	$(INSTALL_DIR) $(1)/usr/share/aurora/modules/firmware
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/modules/firmware/dist/index.js $(1)/usr/share/aurora/modules/firmware/
	$(INSTALL_DIR) $(1)/usr/share/horizont/schema/system
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/modules/firmware/schema/system/firmware.json $(1)/usr/share/horizont/schema/system/
	$(INSTALL_DIR) $(1)/usr/share/aurora/script/firmware
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/modules/firmware/backend/script/firmware/info $(1)/usr/share/aurora/script/firmware/
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/modules/firmware/backend/script/firmware/buildbot $(1)/usr/share/aurora/script/firmware/
endef

define Package/aurora-mod-firmware/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
/etc/init.d/horizont restart 2>/dev/null
exit 0
endef

define Package/aurora-mod-firmware/postrm
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
/etc/init.d/horizont restart 2>/dev/null
exit 0
endef

$(eval $(call BuildPackage,$(PKG_NAME)))
$(eval $(call BuildPackage,aurora-mod-dash-load))
$(eval $(call BuildPackage,aurora-mod-firmware))
