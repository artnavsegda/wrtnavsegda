// Метрики irzOS для CGI и разделов сводки (/usr/share/ucode/irzos/metrics.uc), вариант на
// collectd (пакет irzos-metrics-collectd): данные собирает collectd, история — RRD в
// /tmp/irzos-metrics/rrd/local/ (конфиг — /usr/libexec/irzos-metrics-collectd-conf по
// описаниям модулей /usr/share/irzos/metrics.d/<имя>.collectd.json, настройки — uci
// irzos-metrics.<имя>: interval, keep_hours, keep_days). API — как у своего варианта
// (irzos-metrics, own/metrics.uc): list, latest, history; ряды и единицы — из описаний модулей,
// значения RRD приводятся к ним (scale). Шаг долгой истории — по RRA collectd (окно / строк
// RRA, для суток при шаге 10 с — 240 с), его возвращает step.

import * as fs from 'fs';

const BACKEND = 'collectd';
const DIR = getenv('IRZOS_METRICS_DIR') ?? '/usr/share/irzos/metrics.d';
const RRD_DIR = '/tmp/irzos-metrics/rrd/local';
const RRDTOOL = '/usr/bin/rrdtool';

const clamp = (v, lo, hi, def) => {
	v = int(v ?? def);
	return (type(v) == 'int') ? min(hi, max(lo, v)) : def;
};

// описания метрик модулей с настройками из uci (irzos-metrics.<имя>: interval, keep_hours,
// keep_days — как у своего варианта)
function descriptions() {
	let out = {};
	let cur = require('uci').cursor();
	for (let f in sort(fs.glob(DIR + '/*.collectd.json') ?? [])) {
		try {
			let d = json(fs.readfile(f));
			if (type(d?.name) != 'string' || type(d.series) != 'object')
				continue;
			let s = cur?.get_all('irzos-metrics', d.name) ?? {};
			d.interval = clamp(s.interval, 1, 3600, int(d.interval ?? 10));
			d.keep_hours = clamp(s.keep_hours, 1, 48, 1);
			d.keep_days = clamp(s.keep_days, 1, 31, 1);
			out[d.name] = d;
		} catch (e) {}
	}
	return out;
}

function describe(d) {
	let series = {};
	for (let k, s in d.series)
		series[k] = {unit: s.unit, label: s.label};
	return {interval: d.interval, series, windows: {hour: d.keep_hours * 3600, day: d.keep_days * 86400}};
}

// rrdtool fetch: строка имён источников данных, пустая, затем «<время>: <значения>»
function fetch(file, cf, start, res) {
	let p = fs.popen(sprintf("%s fetch '%s' %s -s %d -e now -r %d 2>/dev/null", RRDTOOL, file, cf, start, res));
	if (!p)
		return null;
	let lines = split(p.read('all') ?? '', '\n');
	p.close();
	// заголовок rrdtool 1.0: «timestamp <имена источников>» — время в строках отдельно
	let names = filter(split(trim(lines[0] ?? ''), /\s+/), (n)=>length(n) && n != 'timestamp');
	let rows = [];
	for (let l in lines) {
		let m = match(l, /^\s*(\d+):\s+(.*)$/);
		if (!m)
			continue;
		let vals = split(trim(m[2]), /\s+/);
		push(rows, [+m[1], vals]);
	}
	return {names, rows};
}

function num(s, scale) {
	if (s == null || lc(s) == 'nan' || s == '-nan')
		return null;
	let v = +s;
	if (type(v) != 'double' && type(v) != 'int')
		return null;
	v *= scale;
	return int(v * 10 + (v >= 0 ? 0.5 : -0.5)) / 10.0;
}

function series_data(d, cf, start, res) {
	let t = null, values = {};
	for (let k, s in d.series) {
		let f = fetch(`${RRD_DIR}/${s.rrd}`, cf, start, res);
		let col = f ? index(f.names, s.ds ?? 'value') : -1;
		let byT = {};
		for (let r in f?.rows ?? [])
			byT['' + r[0]] = col >= 0 ? num(r[1][col], s.scale ?? 1) : null;
		// время — по первому ряду, у которого есть данные (шаг у рядов одной метрики один)
		if (t == null && f && length(f.rows))
			t = map(f.rows, (r)=>r[0]);
		values[k] = byT;
	}
	t ??= [];
	let filled = (x)=>length(filter(keys(values), (k)=>values[k]['' + x] != null));
	// начало окна — до создания RRD (пусто во всех рядах)
	while (length(t) && filled(t[0]) == 0)
		shift(t);
	// конец — ещё не закрытые шаги: файлы плагинов обновляются в разные моменты, у части
	// рядов последней строки ещё нет (не больше трёх строк — ряд может пустовать и всегда)
	for (let i = 0; i < 3 && length(t) && filled(t[-1]) < length(keys(values)); i++)
		pop(t);
	let out = {};
	for (let k, byT in values)
		out[k] = map(t, (x)=>byT['' + x] ?? null);
	return {t, values: out};
}

function list() {
	let out = {};
	for (let name, d in descriptions())
		out[name] = describe(d);
	return out;
}

function history(name, range) {
	let d = descriptions()[name];
	if (!d)
		return null;
	let day = range == 'day';
	let now = time();
	let step = day ? 300 : d.interval;
	let window = day ? d.keep_days * 86400 : d.keep_hours * 3600;
	let h = series_data(d, 'AVERAGE', now - window, step);
	let out = {name, ...describe(d), range: day ? 'day' : 'hour',
		step: length(h.t) > 1 ? h.t[1] - h.t[0] : step, t: h.t, values: h.values};
	if (day)
		out.max = series_data(d, 'MAX', now - window, step).values;
	return out;
}

// последнее значение каждого ряда (за последние минуты), время — самое позднее из них
function latest(name) {
	let d = descriptions()[name];
	if (!d)
		return null;
	let iv = d.interval;
	let values = {}, t = null;
	for (let k, s in d.series) {
		let f = fetch(`${RRD_DIR}/${s.rrd}`, 'AVERAGE', time() - 30 * iv, iv);
		let col = f ? index(f.names, s.ds ?? 'value') : -1;
		values[k] = null;
		for (let r in f?.rows ?? []) {
			let v = col >= 0 ? num(r[1][col], s.scale ?? 1) : null;
			if (v != null) {
				values[k] = v;
				t = t == null ? r[0] : max(t, r[0]);
			}
		}
	}
	return {name, ...describe(d), t, values};
}

export { BACKEND, list, latest, history };
