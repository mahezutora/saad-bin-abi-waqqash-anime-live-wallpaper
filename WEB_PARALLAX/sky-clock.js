/* Local time -> light, Hijri date -> moon phase. No network, no DOM. */

const MONTHS = ['Muharram', 'Safar', "Rabi'ul Awal", "Rabi'ul Akhir", 'Jumadil Awal', 'Jumadil Akhir',
  'Rajab', "Sya'ban", 'Ramadhan', 'Syawal', "Dzulqa'dah", 'Dzulhijjah'];
const smooth = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

/** Arithmetic Hijri calendar, only used when the browser lacks Umm al-Qura data. */
function tabular(date) {
  const jd = Math.floor(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 864e5) + 2440588;
  let l = jd - 1948440 + 10632; const n = Math.floor((l - 1) / 10631); l = l - 10631 * n + 354;
  const j = Math.floor((10985 - l) / 5316) * Math.floor((50 * l) / 17719) + Math.floor(l / 5670) * Math.floor((43 * l) / 15238);
  l = l - Math.floor((30 - j) / 15) * Math.floor((17719 * j) / 50) - Math.floor(j / 16) * Math.floor((15238 * j) / 43) + 29;
  const month = Math.floor((24 * l) / 709);
  return { day: l - Math.floor((709 * month) / 24), month, year: 30 * n + j - 30 };
}
let formatter = null;
try {
  const f = new Intl.DateTimeFormat('en-u-ca-islamic-umalqura-nu-latn', { day: 'numeric', month: 'numeric', year: 'numeric' });
  if (f.resolvedOptions().calendar === 'islamic-umalqura') formatter = f;
} catch { /* keep the fallback */ }

/** Hijri date; the Islamic day starts at sunset. */
export function hijri(now, sunset, offset = 0) {
  const d = new Date(now);
  d.setDate(d.getDate() + offset + (d.getHours() + d.getMinutes() / 60 >= sunset ? 1 : 0));
  let r;
  if (formatter) {
    const p = Object.fromEntries(formatter.formatToParts(d).map((x) => [x.type, parseInt(x.value, 10)]));
    r = { day: p.day, month: p.month, year: p.year };
  }
  if (!r || !(r.day && r.month && r.year)) r = tabular(d);
  return { ...r, text: `${r.day} ${MONTHS[r.month - 1]} ${r.year} H` };
}

/** Light weights for an hour 0..24. What is left of day + night is the golden hour of the original picture. */
export function light(hour, sunrise, sunset) {
  const day = smooth(sunrise + .5, sunrise + 2, hour) * (1 - smooth(sunset - 2.2, sunset - .6, hour));
  const night = 1 - smooth(sunrise - 1.1, sunrise + .1, hour) * (1 - smooth(sunset + .1, sunset + 1.1, hour));
  const span = 24 - sunset + sunrise, since = (hour - sunset + 24) % 24;
  return { day, night, moonPath: Math.min(1, since / span) };
}

/** Phase angle in radians: 0 new, pi full (night of the 14th/15th). */
export const moonAngle = (hijriDay) => (Math.min(hijriDay, 29) / 29.53) * Math.PI * 2;
