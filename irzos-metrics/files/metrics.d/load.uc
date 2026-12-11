// Базовая метрика «load» службы irzos-metrics (пакет irzos-metrics): CPU, занятая память,
// load average — собирается всегда, независимо от установленных модулей. Тот же набор рядов для варианта на collectd — load.collectd.json рядом; значения
// считаются так же, как у плагинов collectd (cpu active, memory used, load shortterm).

// CPU — по разнице /proc/stat с прошлого замера (как top, но без ожидания внутри замера)
function cpu(ctx) {
	let f = split(trim(split(ctx.readfile('/proc/stat') ?? '', '\n')[0]), /\s+/);
	if (f[0] != 'cpu')
		return null;
	let v = map(slice(f, 1, 9), (x)=>+x);
	let idle = v[3] + v[4];                 // idle + iowait
	let total = 0;
	for (let x in v) total += x;
	let p = ctx.state.cpu;
	ctx.state.cpu = {idle, total};
	if (!p || total <= p.total)
		return null;
	// деление целых в ucode — целое: 1.0 *
	return 100 * (1 - 1.0 * (idle - p.idle) / (total - p.total));
}

// занятая память — как у collectd (плагин memory, Linux): total − free − buffers − cached −
// slab, МБ: ряд тот же в обоих вариантах службы метрик
function ram(ctx) {
	let m = {};
	for (let l in split(ctx.readfile('/proc/meminfo') ?? '', '\n')) {
		let r = match(l, /^(\w+):\s+(\d+)/);
		if (r) m[r[1]] = +r[2];
	}
	if (!m.MemTotal)
		return null;
	return 1.0 * (m.MemTotal - m.MemFree - m.Buffers - m.Cached - (m.Slab ?? 0)) / 1024;
}

return {
	name: 'load',
	interval: 10,
	series: {
		cpu:   {unit: '%',  label: 'CPU'},
		ram:   {unit: 'MB', label: 'RAM used'},
		load1: {unit: '',   label: 'Load average (1 min)'},
	},
	collect: function(ctx) {
		let la = split(ctx.readfile('/proc/loadavg') ?? '', ' ')[0];
		return {
			cpu: cpu(ctx),
			ram: ram(ctx),
			load1: la != null && la != '' ? +la : null,
		};
	},
};
