// Метрики irzOS для CGI и разделов сводки (/usr/share/ucode/irzos/metrics.uc). Вариант по
// умолчанию (irzos-metrics): данные — у службы irzos-metrics, объект ubus irzos.metrics.
// Тот же API у варианта на collectd (irzos-metrics-collectd: история — в RRD):
//   list()               -> {<имя>: {interval, series: {<ключ>: {unit, label}}}}
//   latest(name)         -> {name, interval, series, t, values: {<ключ>: число}} | null
//   history(name, range) -> {name, interval, series, range, step, t: [...],
//                            values: {<ключ>: [...]}, max?: {<ключ>: [...]}} | null
//   range: 'hour' (шаг сборщика) или 'day' (шаг 5 мин, среднее; max — максимум за шаг)

const BACKEND = 'own';

function conn() {
	return require('ubus').connect(null, 3);
}

function list() {
	return conn()?.call('irzos.metrics', 'list', {})?.metrics ?? {};
}

function latest(name) {
	return conn()?.call('irzos.metrics', 'latest', {name}) ?? null;
}

function history(name, range) {
	return conn()?.call('irzos.metrics', 'history', {name, range: range == 'day' ? 'day' : 'hour'}) ?? null;
}

export { BACKEND, list, latest, history };
