#!/usr/bin/ucode
// Настройки службы метрик irzos (пакет irzos-metrics, схема /system/metrics):
// uci irzos-metrics, секция load (метрика нагрузки): show_cpu, show_ram, show_load —
// какие графики показывать (читает раздел сводки 0160-load.uc), interval — шаг сбора, с,
// keep_hours и keep_days — сколько хранить истории (читает служба метрик: свой вариант или
// collectd). Как прод-скрипты horizont: set — одно поле в uci без commit (модель отложенных
// изменений прода), apply — перезапуск службы метрик (reload).

import { typify, parse_values, mapping, remapping } from 'horizont.utils';

const OPTIONS_MAP = {
	'show_cpu':   'show-cpu',
	'show_ram':   'show-ram',
	'show_load':  'show-load',
	'keep_hours': 'history-hours',
	'keep_days':  'history-days',
};
const BOOLEANS = ['show_cpu', 'show_ram', 'show_load'];
const NUMBERS  = ['interval', 'keep_hours', 'keep_days'];
const DEFAULTS = { show_cpu: '1', show_ram: '1', show_load: '1', interval: '10', keep_hours: '1', keep_days: '1' };

const ubus = require('ubus').connect();

const action = {
	_get: function() {
		let data = { ...DEFAULTS, ...(ubus.call('uci', 'get', {'config': 'irzos-metrics', 'section': 'load'})?.values ?? {}) };
		let out = {};
		for (let k in BOOLEANS) out[k] = data[k] == '1' || data[k] == 'true';
		for (let k in NUMBERS) out[k] = +data[k];
		return mapping(out, OPTIONS_MAP);
	},

	_set: function(data) {
		if (!data)
			data = parse_values();

		let val = {};
		val[data._option] = typify(data._value);
		val = remapping(val, OPTIONS_MAP);
		for (let k, v in val) {
			if (k in BOOLEANS)
				val[k] = (v === true || v == 1 || v == 'true') ? '1' : '0';
			else if (k in NUMBERS)
				val[k] = '' + int(v);
			else
				delete val[k];
		}
		if (length(val))
			ubus.call('uci', 'set', {'config': 'irzos-metrics', 'section': 'load', 'values': val});
	},

	_apply: function() {
		system('/etc/init.d/irzos-metrics reload >/dev/null 2>&1');
	}
};

if (!length(ARGV))
	printf("%J\n", {'error': 'action not given'});
else {
	let cmd = '_' + shift(ARGV);
	if (!exists(action, cmd))
		printf("%J\n", {'error': 'unknown action'});
	else {
		let x = action[cmd]();
		if (x)
			printf("%J\n", x);
	}
}
