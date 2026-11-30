import { createRequire } from 'node:module';
import fs from 'node:fs';

const require = createRequire(import.meta.url);
const { chromium } = require('C:/Users/adary/.gemini/antigravity/scratch/lead-gen-scraper/server/node_modules/playwright');

async function scrapeOneAtlas(browser, dirUrl, maxPages = 25) {
  const context = await browser.newContext({
    userAgent:
      'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
  });
  const page = await context.newPage();

  let capturedHeaders = null;
  let searchTemplate = null;

  page.on('request', (req) => {
    const u = req.url();
    if (u.includes('api-internal.weblinkconnect.com')) {
      const hdrs = req.headers();
      if (hdrs.authorization && !capturedHeaders) {
        capturedHeaders = { ...hdrs };
        delete capturedHeaders['content-length'];
        delete capturedHeaders['host'];
      }
      if (u.includes('/listing/search') && req.method() === 'POST') {
        try {
          searchTemplate = req.postDataJSON();
        } catch {}
      }
    }
  });

  try {
    const resultsUrl = new URL('/atlas/directory/results?PageSize=50&PageNumber=1', dirUrl).toString();
    await page.goto(resultsUrl, { waitUntil: 'domcontentloaded', timeout: 20000 }).catch(() => {});
    const title = await page.title().catch(() => '');
    if (/just a moment|attention required|verify/i.test(title)) {
      return { blocked: true, error: `Anti-bot page: ${title}`, listings: [] };
    }

    for (let i = 0; i < 24 && (!capturedHeaders || !searchTemplate); i++) {
      await page.waitForTimeout(350);
    }

    if (!capturedHeaders) {
      // Fallback: check /atlas/directory/search
      const searchUrl = new URL('/atlas/directory/search', dirUrl).toString();
      await page.goto(searchUrl, { waitUntil: 'domcontentloaded', timeout: 15000 }).catch(() => {});
      for (let i = 0; i < 18 && !capturedHeaders; i++) {
        await page.waitForTimeout(350);
      }
    }

    if (!capturedHeaders) {
      return { blocked: false, error: 'Could not obtain Atlas API headers', listings: [] };
    }

    const result = await page.evaluate(
      async ({ hdrs, tmpl, maxPagesArg }) => {
        const cleanHeaders = {};
        for (const [k, v] of Object.entries(hdrs)) {
          if (!k.startsWith(':') && !['host', 'content-length', 'connection', 'cookie'].includes(k.toLowerCase())) {
            cleanHeaders[k] = v;
          }
        }
        cleanHeaders['content-type'] = 'application/json';
        cleanHeaders['accept'] = 'application/json';

        const allListings = [];
        const baseBody = tmpl && typeof tmpl === 'object' ? { ...tmpl } : { OrderBy: '', DirectorySearchOrder: 0, SettingBatch: '' };
        const started = Date.now();
        for (let pageNum = 1; pageNum <= maxPagesArg; pageNum++) {
          if (Date.now() - started > 75000) {
            return { listings: allListings, status: 200, err: 'time_cap_reached' };
          }
          const body = { ...baseBody, PageNumber: pageNum, PageSize: 100 };
          try {
            const resp = await fetch(
              'https://api-internal.weblinkconnect.com/api/website/v2/listing/search',
              {
                method: 'POST',
                headers: cleanHeaders,
                body: JSON.stringify(body),
                signal: AbortSignal.timeout(45000),
              }
            );
            if (!resp.ok) {
              return { listings: allListings, status: resp.status };
            }
            const data = await resp.json();
            const items = Array.isArray(data)
              ? data
              : data?.Result || data?.result || data?.Listings || data?.Results || [];
            if (!items.length) break;
            allListings.push(...items);
            if (data?.TotalPages && pageNum >= data.TotalPages) break;
            if (items.length < 100) break;
          } catch (e) {
            return { listings: allListings, status: 0, err: String(e) };
          }
        }
        return { listings: allListings, status: 200 };
      },
      { hdrs: capturedHeaders, tmpl: searchTemplate, maxPagesArg: maxPages }
    );

    return {
      blocked: false,
      error: result.err || '',
      status: result.status,
      listings: result.listings || [],
    };
  } catch (err) {
    return { blocked: false, error: err.message, listings: [] };
  } finally {
    await context.close().catch(() => {});
  }
}

async function runBatch(targetsPath, outPath) {
  const targets = JSON.parse(fs.readFileSync(targetsPath, 'utf-8'));
  const browser = await chromium.launch({ headless: true });
  const results = [];
  try {
    // Run 3 contexts concurrently
    for (let i = 0; i < targets.length; i += 1) {
      const slice = targets.slice(i, i + 1);
      const batchRes = await Promise.all(
        slice.map(async (t) => {
          const r = await scrapeOneAtlas(browser, t.directory_url, 40);
          console.error(`[Atlas] ${t.state} | ${t.name} -> ${r.listings.length} listings (err=${r.error || 'none'})`);
          return { id: t.id, ...r };
        })
      );
      results.push(...batchRes);
    }
  } finally {
    await browser.close();
  }
  fs.writeFileSync(outPath, JSON.stringify(results), 'utf-8');
}

const modeArg = process.argv[2];
if (modeArg === '--batch') {
  runBatch(process.argv[3], process.argv[4]).catch((e) => {
    console.error(e);
    process.exit(1);
  });
} else {
  const browser = await chromium.launch({ headless: true });
  try {
    const res = await scrapeOneAtlas(modeArg, process.argv[3] ? 25 : 25);
    const json = JSON.stringify(res, null, 2);
    if (process.argv[3]) fs.writeFileSync(process.argv[3], json, 'utf-8');
    else process.stdout.write(json);
  } finally {
    await browser.close();
  }
}
