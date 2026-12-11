include $(TOPDIR)/rules.mk
-include ../fw-version.mk

# Модуль сводки Halo «dash-load»: график нагрузки — CPU, занятая память, load average за час и
# за сутки. Данные — служба метрик irzOS (виртуальный irzos-metrics-backend: irzos-metrics или
# irzos-metrics-collectd): метрика load — базовая в пакете irzos-metrics, раздел load сводки (dashboard.d horizont) — последняя точка, история —
# CGI модуля /script/dash-load/history. Загрузка отложенная (без preload). Настройки — схема /system/metrics пакета
# irzos-metrics (какие графики, шаг сбора, сколько истории; uci irzos-metrics.load, применяет
# reload службы метрик).
PKG_NAME:=halo-mod-dash-load

include ../halo.mk
include $(INCLUDE_DIR)/package.mk

define Package/$(PKG_NAME)
$(call Halo/ModuleDefault)
	TITLE:=Halo dashboard module: load chart
	EXTRA_DEPENDS:=halo-svelte-$(HALO_SVELTE), halo-runtime-$(HALO_RUNTIME), irzos-metrics-backend
endef

define Package/$(PKG_NAME)/description
	Halo dashboard: CPU, memory and load average chart (last hour and day)
endef

define Build/Compile
	$(call Halo/ModuleCompile,dash-load)
endef

define Package/$(PKG_NAME)/install
	$(INSTALL_DIR) $(1)/usr/share/halo/modules/dashboard/load
	$(CP) $(PKG_BUILD_DIR)/modules/dash-load/dist/* $(1)/usr/share/halo/modules/dashboard/load/
	$(INSTALL_DIR) $(1)/usr/share/horizont/script/dashboard.d
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/modules/dash-load/backend/dashboard.d/0160-load.uc $(1)/usr/share/horizont/script/dashboard.d/
	# CGI истории модуля: служба irzos-metrics про HTTP не знает
	$(INSTALL_DIR) $(1)/usr/share/halo/script/dash-load
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/modules/dash-load/backend/script/dash-load/history $(1)/usr/share/halo/script/dash-load/
endef

# halo-modules перечитывает и сборщики службы метрик (reload irzos-metrics)
define Package/$(PKG_NAME)/postinst
#!/bin/sh
$(call Halo/Modules)
$(call Halo/ResetSchemas)
exit 0
endef

define Package/$(PKG_NAME)/postrm
#!/bin/sh
$(call Halo/Modules)
$(call Halo/ResetSchemas)
exit 0
endef

$(eval $(call BuildPackage,$(PKG_NAME)))
