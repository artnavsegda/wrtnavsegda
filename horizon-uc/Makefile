include $(TOPDIR)/rules.mk
-include ../fw-version.mk

PKG_NAME:=horizon-uc
# в irzos-feeds версия и номер выпуска — как у остальных пакетов (fw-version.mk);
# локальный фид (ферма, alpha) — rolling: номер выпуска от фермы (HALO_RELEASE, UTC),
# иначе opkg не увидит пересборку и публикация отклонит ту же версию
PKG_VERSION:=$(if $(FW_MAJOR),$(FW_MAJOR).$(FW_MINOR),0.1)
PKG_RELEASE:=$(if $(FW_MAJOR),$(call calc_pkg_release,$(CURDIR),OSS),$(or $(HALO_RELEASE),1))

PKG_SOURCE_PROTO:=git
PKG_SOURCE_URL:=git@github.com:artnavsegda/horizon-uc.git
PKG_SOURCE_SUBDIR:=$(PKG_NAME)-$(PKG_VERSION)
# коммит: сборка прошивки — закреплённый HORIZON_UC_PINNED (воспроизводимость);
# локальный фид — последний коммит ветки HORIZON_UC_BRANCH (нет доступа — пин);
# альфа 2.0 собирается из scgi (рабочая ветка: SCGI, Halo pronto)
HORIZON_UC_PINNED:=30cc82fb43941e43becec0d6fd88428118920d8c
HORIZON_UC_BRANCH?=scgi
ifneq ($(FW_MAJOR),)
  HORIZON_UC_COMMIT:=$(HORIZON_UC_PINNED)
else
  HORIZON_UC_COMMIT:=$(shell git ls-remote $(PKG_SOURCE_URL) refs/heads/$(HORIZON_UC_BRANCH) 2>/dev/null | cut -f1)
  ifeq ($(HORIZON_UC_COMMIT),)
    $(warning horizon-uc: no access to $(PKG_SOURCE_URL) ($(HORIZON_UC_BRANCH)), using the pinned commit)
    HORIZON_UC_COMMIT:=$(HORIZON_UC_PINNED)
  endif
endif
PKG_SOURCE_VERSION:=$(HORIZON_UC_COMMIT)
PKG_SOURCE:=$(PKG_NAME)-$(PKG_VERSION)-$(PKG_SOURCE_VERSION).tar.gz
# PKG_MIRROR_HASH не задаём: с ним OpenWrt сначала ищет наш тарбол на
# зеркалах (sources.openwrt.org и т.п.) и теряет минуты на 404; исходник — git.

# отладка: собрать из рабочей копии вместо коммита — HORIZON_UC_SRC=<каталог> make …
# (USE_SOURCE_DIR в командной строке подменил бы исходники и всем зависимостям)
ifneq ($(HORIZON_UC_SRC),)
  USE_SOURCE_DIR:=$(HORIZON_UC_SRC)
endif

PKG_MAINTAINER:=iRZ Electronics <irz.net>

include $(INCLUDE_DIR)/package.mk

define Package/$(PKG_NAME)/Default
	SECTION:=custom
	CATEGORY:=irzOS
	PKGARCH:=all
endef

# маршруты SCGI (/script/dashboard, /script/wrapper — их отдаёт horizon на 65002) есть
# только в ветке scgi; прошивочные сборки (FW_MAJOR) остаются на CGI, модуль им не нужен
ifneq ($(FW_MAJOR),)
HORIZON_UC_SCGI_DEPENDS:=
else
HORIZON_UC_SCGI_DEPENDS:=+lighttpd-mod-scgi
endif

# замена horizont: демон на ucode, схемы и скрипты в /usr/share/horizon; по прод-путям
# /usr/share/horizont — то, что ищут веб-интерфейсы (script/: aurora, halo) и пакеты iRZ
# (lib/, модуль horizont.utils, dashboard.d)
define Package/$(PKG_NAME)
$(call Package/$(PKG_NAME)/Default)
	TITLE:=irzOS backend service and scripts (ucode)
	DEPENDS:= \
		+ucode \
		+ucode-mod-fs \
		+ucode-mod-math \
		+ucode-mod-socket \
		+ucode-mod-struct \
		+ucode-mod-ubus \
		+ucode-mod-uci \
		+ucode-mod-uloop \
		+ucode-mod-inotify \
		+ucode-mod-pam \
		+rpcd \
		$(HORIZON_UC_SCGI_DEPENDS)
	CONFLICTS:=horizont
endef

define Package/$(PKG_NAME)/description
	Backend (ucode), replaces horizont
endef

define Package/zenith-uc
$(call Package/$(PKG_NAME)/Default)
	TITLE:=irzOS cli interface (ucode)
	DEPENDS:=+$(PKG_NAME) +ucode-mod-readline
	CONFLICTS:=zenith
endef

define Package/zenith-uc/description
	CLI (ucode), replaces zenith
endef

# TUI (ncurses): модель схем переиспользует zenith, протокол — horizon-uc; модуль
# ncurses — из irzos-packages (ucode-mod-ncurses)
define Package/azmuth-uc
$(call Package/$(PKG_NAME)/Default)
	TITLE:=irzOS pseudographic TUI (ucode)
	DEPENDS:=+ucode-mod-ncurses +zenith-uc
endef

define Package/azmuth-uc/description
	TUI (ucode + ncurses): schema tree, dashboard, lists and forms
endef

# всё на ucode — собирать нечего
define Build/Compile
endef

define Package/$(PKG_NAME)/install
	$(INSTALL_DIR) $(1)/usr/share/horizon
	$(CP) $(PKG_BUILD_DIR)/horizon $(PKG_BUILD_DIR)/utils $(1)/usr/share/horizon/
	$(CP) $(PKG_BUILD_DIR)/schema $(PKG_BUILD_DIR)/include $(PKG_BUILD_DIR)/script $(1)/usr/share/horizon/
	$(CP) $(PKG_BUILD_DIR)/test/langs $(1)/usr/share/horizon/
	# мок — только стенд: на устройстве отсутствующий скрипт остаётся ошибкой
	$(RM) $(1)/usr/share/horizon/script/mock.uc

	# CGI веб-интерфейсов: lighttpd выполняет /script/* по #!. В ветке scgi сводку отдаёт
	# horizon (разделы dashboard/, /script/dashboard — SCGI), в main — CGI с dashboard.d
	$(INSTALL_DIR) $(1)/usr/share/horizont/script
	for f in wrapper auth logout dashboard upload; do \
		[ ! -f $(PKG_BUILD_DIR)/www/$$$$f.uc ] || \
		$(INSTALL_BIN) $(PKG_BUILD_DIR)/www/$$$$f.uc $(1)/usr/share/horizont/script/$$$$f; \
	done
	if [ -d $(PKG_BUILD_DIR)/www/dashboard.d ]; then \
		$(INSTALL_DIR) $(1)/usr/share/horizont/script/dashboard.d; \
		$(CP) $(PKG_BUILD_DIR)/www/dashboard.d/* $(1)/usr/share/horizont/script/dashboard.d/; \
	fi
	# SCGI-ветка: потоковые команды (bypass: журнал, ping, скачивание) horizon отдаёт
	# 307 на CGI-обёртку /script/stream (HORIZON_CGI_URL) — тот же wrapper под этим именем
	if [ -f $(PKG_BUILD_DIR)/files/etc/lighttpd/halo.d/90-scgi.conf ]; then \
		$(INSTALL_BIN) $(PKG_BUILD_DIR)/www/wrapper.uc $(1)/usr/share/horizont/script/stream; \
	fi
	[ ! -d $(PKG_BUILD_DIR)/dashboard ] || $(CP) $(PKG_BUILD_DIR)/dashboard $(1)/usr/share/horizon/

	# из прод-horizont: их подключают скрипты и хуки пакетов iRZ
	$(INSTALL_DIR) $(1)/usr/share/horizont/lib $(1)/usr/share/ucode/horizont
	$(CP) $(PKG_BUILD_DIR)/files/usr/share/horizont/lib/envs.sh \
		$(PKG_BUILD_DIR)/files/usr/share/horizont/lib/function.sh \
		$(PKG_BUILD_DIR)/files/usr/share/horizont/lib/netifd-proto.uc \
		$(1)/usr/share/horizont/lib/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/files/usr/share/ucode/horizont/utils.uc $(1)/usr/share/ucode/horizont/

	$(INSTALL_DIR) $(1)/etc/init.d $(1)/usr/bin
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/files/etc/init.d/horizon $(1)/etc/init.d/
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/files/etc/init.d/horizont $(1)/etc/init.d/
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/files/usr/bin/hostname $(1)/usr/bin/
	# процесс демона называется horizont: хуки iRZ проверяют `pidof horizont`
	$(LN) ucode $(1)/usr/bin/horizont

	# SCGI-маршруты веб-сервера (ветка scgi): /script/dashboard и /script/wrapper
	# отдаёт horizon на 65002; на роутере конфиг подключает шаблон halo (halo.d/*.conf),
	# на стенде маршруты — в files/etc/lighttpd/conf.d/90-frontend.conf
	if [ -f $(PKG_BUILD_DIR)/files/etc/lighttpd/halo.d/90-scgi.conf ]; then \
		$(INSTALL_DIR) $(1)/etc/lighttpd/halo.d; \
		$(INSTALL_DATA) $(PKG_BUILD_DIR)/files/etc/lighttpd/halo.d/90-scgi.conf $(1)/etc/lighttpd/halo.d/; \
	fi
endef

define Package/zenith-uc/install
	$(INSTALL_DIR) $(1)/usr/share/horizon $(1)/usr/bin
	$(CP) $(PKG_BUILD_DIR)/zenith $(1)/usr/share/horizon/
	$(RM) $(1)/usr/share/horizon/zenith/test.uc
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/files/usr/bin/zenith $(1)/usr/bin/
endef

define Package/azmuth-uc/install
	$(INSTALL_DIR) $(1)/usr/share/horizon $(1)/usr/bin
	$(CP) $(PKG_BUILD_DIR)/azmuth $(1)/usr/share/horizon/
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/files/usr/bin/azmuth $(1)/usr/bin/
endef

define Package/$(PKG_NAME)/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
/etc/init.d/horizon enable
/etc/init.d/horizon restart
# SCGI-маршруты подключаются из halo.d — lighttpd пересобирает конфиг при старте
[ ! -x /etc/init.d/lighttpd ] || /etc/init.d/lighttpd restart
exit 0
endef

define Package/$(PKG_NAME)/prerm
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
/etc/init.d/horizon stop
/etc/init.d/horizon disable
exit 0
endef

$(eval $(call BuildPackage,$(PKG_NAME)))
$(eval $(call BuildPackage,zenith-uc))
