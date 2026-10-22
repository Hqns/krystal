import gplay from 'google-play-scraper';
import fs from 'node:fs';

const apps = [
  ['purestatus', 'com.damtechdesigns.purepixel'],
  ['hdstatusuploader', 'com.risingapps.hdstatusuploader'],
];

const out = {};
for (const [name, appId] of apps) {
  try {
    const info = await gplay.app({ appId, lang: 'en', country: 'us' });
    const batches = [];
    for (const sort of [gplay.sort.NEWEST, gplay.sort.RATING]) {
      try {
        const r = await gplay.reviews({
          appId, lang: 'en', country: 'us', sort, num: 400,
        });
        batches.push(...r.data);
      } catch (e) {
        console.error(name, sort, e.message);
      }
    }
    const seen = new Set();
    const rows = [];
    for (const r of batches) {
      if (seen.has(r.id)) continue;
      seen.add(r.id);
      rows.push({
        score: r.score,
        text: (r.text || '').trim(),
        version: r.version,
        date: r.date,
        thumbs: r.thumbsUp,
      });
    }
    out[name] = {
      title: info.title,
      installs: info.installs,
      score: info.score,
      reviews: info.reviews,
      version: info.version,
      updated: info.updated,
      rows,
    };
    console.log(name, rows.length, 'reviews');
  } catch (e) {
    console.error(name, 'FAILED', e.message);
  }
}

fs.writeFileSync(new URL('./reviews.json', import.meta.url), JSON.stringify(out, null, 2));
