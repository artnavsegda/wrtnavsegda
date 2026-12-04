include $(TOPDIR)/rules.mk
-include ../fw-version.mk

# Halo на протоколе horizon-uc (ветка pronto donyx) — полная замена веб-интерфейса на alpha:
# тот же layout и корень /usr/share/halo, что у halo, никакого /halo/ рядом с прод-мордой.
# Отличия от halo:
#  - исходник — ветка pronto (HALO_BRANCH/HALO_PINNED до include halo.mk);
#  - CGI и схемы берутся у horizon-uc по его прод-путям (/usr/share/horizont/script,
#    /usr/share/horizon), прод-файлы horizont (script/subscript, schema) не ставятся;
#  - API Halo pronto — /wrapper.uc (не только /script/wrapper): шаблон lighttpd исполняет
#    его как CGI, ссылка wrapper.uc → script/wrapper лежит в корне;
#  - CONFLICTS с прод-мордой: на роутере остаётся ровно один стек (horizont+aurora/halo
#    или horizon-uc+halo-pronto), одновременно они не живут.
PKG_NAME:=halo-pronto
HALO_BRANCH:=pronto
# запасной пин, если до GitHub с веткой не достучаться (сборка без FW_MAJOR/HALO_SRC берёт
# последний коммит ветки, как у halo)
HALO_PINNED:=9d147352ad5dd899cf6fb8b4bd84155e5193684d

include ../halo.mk
include $(INCLUDE_DIR)/package.mk

define Package/$(PKG_NAME)/Default
	SECTION:=custom
	CATEGORY:=irzOS
	PKGARCH:=all
	# рантайм общий с halo: модули halo-mod-* зависят от этих виртуальных пакетов и ставятся
	# и на halo, и на halo-pronto
	PROVIDES:=halo-svelte-$(HALO_SVELTE) halo-runtime-$(HALO_RUNTIME)
endef

define Package/$(PKG_NAME)
$(call Package/$(PKG_NAME)/Default)
	TITLE:=irzOS web interface (Halo for horizon-uc)
	DEPENDS:= \
		+horizon-uc \
		+@LIGHTTPD_SSL \
		+lighttpd \
		+lighttpd-mod-cgi \
		+!LINUX_4_14:lighttpd-mod-openssl \
		+lighttpd-mod-redirect \
		+lighttpd-mod-setenv
	CONFLICTS:=aurora halo halo-preview
endef

define Package/$(PKG_NAME)/description
	WEB (Svelte) for horizon-uc, replaces aurora and halo
endef

define Build/Compile
	$(call Halo/Npm)
	$(call Halo/Build,$(PKG_BUILD_DIR)/pkg-files,/)
endef

define Package/$(PKG_NAME)/install
	# общие с halo файлы — из ../halo (одна правка на оба пакета), свой только шаблон lighttpd
	$(INSTALL_DIR) $(1)/etc/init.d $(1)/etc/lighttpd $(1)/etc/board.d $(1)/etc/ssl
	$(INSTALL_BIN) ../halo/openwrt/etc/init.d/lighttpd $(1)/etc/init.d/lighttpd
	# envs.sh lighttpd запускает через include_shell — файл должен быть исполняемым
	$(INSTALL_BIN) ../halo/openwrt/etc/lighttpd/envs.sh $(1)/etc/lighttpd/envs.sh
	$(INSTALL_DATA) ./openwrt/etc/lighttpd/template.conf $(1)/etc/lighttpd/template.conf
	$(INSTALL_DATA) ../halo/openwrt/etc/board.d/99-lighttpd $(1)/etc/board.d/99-lighttpd

	$(INSTALL_DIR) $(1)/usr/share/halo
	$(LN) -sf /usr/share/horizon/schema $(1)/usr/share/halo/schema
	$(LN) -sf /usr/share/horizon/include $(1)/usr/share/halo/include
	$(CP) $(PKG_BUILD_DIR)/pkg-files/* $(1)/usr/share/halo/
	$(call Halo/InstallCommon,$(1),../halo)

ifeq ($(DONYX), 1)
	$(CP) ../halo/ssl/ssl-config-dnx $(1)/etc/ssl/https-tls.cnf
else
	$(CP) ../halo/ssl/ssl-config-irz $(1)/etc/ssl/https-tls.cnf
endif

	# CGI horizon-uc по прод-путям (пакет horizon-uc); board в horizon-uc нет, а dashboard.d
	# нужен CGI-варианту сводки (в scgi-ветке просто останется ссылкой в никуда — сводку
	# отдаёт horizon)
	for f in auth logout dashboard dashboard.d upload wrapper; do \
		$(LN) -sf /usr/share/horizont/script/$$$$f $(1)/usr/share/halo/script/; \
	done
	# Halo pronto ходит в API по /wrapper.uc (см. шаблон)
	$(LN) -sf script/wrapper $(1)/usr/share/halo/wrapper.uc
endef

# манифест модулей (modules/manifest.js подключает index.html); светлый рестарт — как у halo
define Package/$(PKG_NAME)/postinst
#!/bin/sh
sh "$${IPKG_INSTROOT}/usr/libexec/halo-modules"
[ -n "$${IPKG_INSTROOT}" ] && exit 0
/etc/init.d/lighttpd enable
/etc/init.d/lighttpd restart
exit 0
endef

# opkg не удаляет ссылки на каталоги и не знает о манифесте — убрать
define Package/$(PKG_NAME)/postrm
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
rm -f /usr/share/halo/modules/manifest.js
exit 0
endef

$(eval $(call BuildPackage,$(PKG_NAME)))
