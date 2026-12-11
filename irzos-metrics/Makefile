include $(TOPDIR)/rules.mk

# irzOS metrics: служба сбора и хранения метрик (кольца в RAM) и библиотека ucode для
# потребителей — CGI модулей и разделов сводки. Сборщики модулей — /usr/share/irzos/metrics.d/
# (<имя>.uc для своей службы, <имя>.collectd.json для варианта на collectd).
#
# Два взаимозаменяемых варианта с одним API (виртуальный пакет irzos-metrics-backend):
#   irzos-metrics           — своя служба на ucode (по умолчанию: без новых пакетов прошивки);
#   irzos-metrics-collectd  — collectd с RRD (готовые плагины; ≈270 КБ флеша).
# API — библиотека irzos.metrics (/usr/share/ucode/irzos/metrics.uc): list(), latest(name),
# history(name, range); объект ubus irzos.metrics; настройки — uci irzos-metrics.<имя>.
#
# Исходник пока лежит здесь (wrtnavsegda); после теста переедет в irzos-feeds.
PKG_NAME:=irzos-metrics
PKG_VERSION:=0.1
PKG_RELEASE:=$(shell date -u +%y%m%d%H%M)
PKG_MAINTAINER:=iRZ Electronics <irz.net>

include $(INCLUDE_DIR)/package.mk

define Package/irzos-metrics/Default
	SECTION:=custom
	CATEGORY:=irzOS
	PKGARCH:=all
	PROVIDES:=irzos-metrics-backend
endef

define Package/irzos-metrics
$(call Package/irzos-metrics/Default)
	TITLE:=irzOS background metrics (ucode service)
	DEPENDS:=+ucode +ucode-mod-fs +ucode-mod-uloop +ucode-mod-ubus
	CONFLICTS:=irzos-metrics-collectd halo-metrics halo-metrics-collectd
endef

define Package/irzos-metrics/description
	Background metrics for irzOS modules: own ucode service with ring history in RAM
endef

define Package/irzos-metrics-collectd
$(call Package/irzos-metrics/Default)
	TITLE:=irzOS background metrics (collectd + RRD)
	DEPENDS:=+ucode +ucode-mod-fs +collectd +collectd-mod-rrdtool +rrdtool1 \
		+collectd-mod-cpu +collectd-mod-memory +collectd-mod-load +collectd-mod-interface
	CONFLICTS:=irzos-metrics halo-metrics halo-metrics-collectd
endef

define Package/irzos-metrics-collectd/description
	Background metrics for irzOS modules over collectd with RRD in RAM (same API as irzos-metrics)
endef

define Build/Compile
endef

define Package/irzos-metrics/install
	$(INSTALL_DIR) $(1)/usr/share/irzos/metrics.d $(1)/usr/share/ucode/irzos $(1)/etc/init.d $(1)/usr/libexec
	$(INSTALL_BIN) $(CURDIR)/files/own/usr/libexec/irzos-metrics $(1)/usr/libexec/
	$(INSTALL_BIN) $(CURDIR)/files/own/etc/init.d/irzos-metrics $(1)/etc/init.d/
	$(INSTALL_DATA) $(CURDIR)/files/own/usr/share/ucode/irzos/metrics.uc $(1)/usr/share/ucode/irzos/
	# базовые метрики: собираются всегда, модули добавляют свои
	$(INSTALL_DATA) $(CURDIR)/files/metrics.d/* $(1)/usr/share/irzos/metrics.d/
	$(INSTALL_DIR) $(1)/usr/share/horizont/schema/system $(1)/usr/share/horizont/script/subscript/system $(1)/etc/uci-defaults
	$(INSTALL_DATA) $(CURDIR)/files/schema/system/metrics.json $(1)/usr/share/horizont/schema/system/
	$(INSTALL_BIN) $(CURDIR)/files/script/subscript/system/metrics.uc $(1)/usr/share/horizont/script/subscript/system/
	$(INSTALL_BIN) $(CURDIR)/files/uci-defaults/95_irzos-metrics $(1)/etc/uci-defaults/
endef

define Package/irzos-metrics-collectd/install
	$(INSTALL_DIR) $(1)/usr/share/irzos/metrics.d $(1)/usr/share/ucode/irzos $(1)/etc/init.d $(1)/usr/libexec
	$(INSTALL_BIN) $(CURDIR)/files/collectd/usr/libexec/irzos-metrics-collectd-conf $(1)/usr/libexec/
	$(INSTALL_BIN) $(CURDIR)/files/collectd/etc/init.d/irzos-metrics $(1)/etc/init.d/
	$(INSTALL_DATA) $(CURDIR)/files/collectd/usr/share/ucode/irzos/metrics.uc $(1)/usr/share/ucode/irzos/
	# базовые метрики: собираются всегда, модули добавляют свои
	$(INSTALL_DATA) $(CURDIR)/files/metrics.d/* $(1)/usr/share/irzos/metrics.d/
	$(INSTALL_DIR) $(1)/usr/share/horizont/schema/system $(1)/usr/share/horizont/script/subscript/system $(1)/etc/uci-defaults
	$(INSTALL_DATA) $(CURDIR)/files/schema/system/metrics.json $(1)/usr/share/horizont/schema/system/
	$(INSTALL_BIN) $(CURDIR)/files/script/subscript/system/metrics.uc $(1)/usr/share/horizont/script/subscript/system/
	$(INSTALL_BIN) $(CURDIR)/files/uci-defaults/95_irzos-metrics $(1)/etc/uci-defaults/
endef

define Package/irzos-metrics/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] || { /etc/init.d/irzos-metrics enable; /etc/init.d/irzos-metrics restart; }
exit 0
endef

define Package/irzos-metrics-collectd/postinst
#!/bin/sh
# штатная служба collectd пакета не нужна: collectd запускает irzos-metrics со своим конфигом
[ -n "$${IPKG_INSTROOT}" ] || {
	/etc/init.d/collectd disable 2>/dev/null; /etc/init.d/collectd stop 2>/dev/null
	/etc/init.d/irzos-metrics enable; /etc/init.d/irzos-metrics restart
}
exit 0
endef

define Package/irzos-metrics/prerm
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] || { /etc/init.d/irzos-metrics stop; /etc/init.d/irzos-metrics disable; }
exit 0
endef
Package/irzos-metrics-collectd/prerm=$(Package/irzos-metrics/prerm)

$(eval $(call BuildPackage,irzos-metrics))
$(eval $(call BuildPackage,irzos-metrics-collectd))
