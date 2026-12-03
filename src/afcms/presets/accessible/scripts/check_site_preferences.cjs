// Проверяет результат afcms build в Chromium через Playwright.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require(process.env.AFCMS_PLAYWRIGHT || 'playwright');

const output = path.resolve(process.argv[2] || '.build/site');
const origin = 'http://afcms.test';
const types = {
  '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript',
  '.mjs': 'text/javascript', '.woff2': 'font/woff2', '.webp': 'image/webp',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml',
};

async function run() {
  const manifest = JSON.parse(await fs.readFile(path.join(output, '_afcms/manifest.json'), 'utf8'));
  const pages = manifest.pages;
  const home = process.argv[3] ? Object.values(pages).find(page => page.url === process.argv[3]) : pages.home;
  assert.ok(home, 'Укажите URL главной после пути сборки');
  const cookie = pages[process.argv[4] || 'cookie-info'];
  const privacy = pages[process.argv[5] || 'privacy-policy'];
  assert.ok(cookie && privacy, 'Проверьте ID страниц с описанием cookie и политики');
  const prefix = home.url.replace(/\/$/, '');
  const errors = [];
  const browser = await chromium.launch({ executablePath: process.env.AFCMS_CHROMIUM_EXECUTABLE });
  let contexts = 0;

  async function newContext(width, storage = 'normal') {
    const context = await browser.newContext({ viewport: { width, height: 850 } });
    context.setDefaultTimeout(10000);
    contexts++;
    await context.addInitScript(mode => {
      window.testSpeech = { utterances: [], cancellations: 0 };
      Object.defineProperty(window, 'SpeechSynthesisUtterance', {
        value: class { constructor(text) { this.text = text; } },
      });
      Object.defineProperty(window, 'speechSynthesis', {
        value: mode === 'unavailable' ? undefined : {
          getVoices: () => [{ name: 'Test Russian', lang: 'ru-RU', default: true }],
          speak: utterance => window.testSpeech.utterances.push(utterance),
          cancel: () => { window.testSpeech.cancellations++; },
        },
      });
      if (mode === 'denied') {
        Object.defineProperty(window, 'localStorage', {
          get() { throw new DOMException('Blocked', 'SecurityError'); },
        });
      }
      if (mode === 'corrupt' && location.origin === 'http://afcms.test') {
        document.addEventListener('readystatechange', () => {
          if (document.readyState === 'interactive') {
            const site = document.body.dataset.preferencesSite;
            localStorage.setItem(site + '-low-vision-settings', '{invalid');
            localStorage.setItem(site + '-low-vision', '1');
          }
        });
      }
    }, storage);
    await context.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) {
        // All tests are local. Never send metrics or requests to partner sites.
        await route.fulfill({ status: 200, body: '' });
        return;
      }
      const relative = decodeURIComponent(url.pathname).slice(prefix.length).replace(/^\//, '');
      const file = path.resolve(output, relative.endsWith('/') || !relative ? relative + 'index.html' : relative);
      try {
        assert.ok((!prefix || url.pathname.startsWith(prefix + '/')) && file.startsWith(output + path.sep), 'Ресурс вне каталога сборки');
        await route.fulfill({ body: await fs.readFile(file), contentType: types[path.extname(file)] || 'application/octet-stream' });
      } catch (error) {
        errors.push(error.message);
        await route.fulfill({ status: 404 });
      }
    });
    context.on('page', page => {
      page.on('pageerror', error => errors.push(error.message));
      page.on('console', message => {
        if (message.type() === 'error') errors.push(message.text());
      });
    });
    return context;
  }

  async function activate(page) {
    await page.locator('[data-low-vision-toggle]:visible').first().press('Enter');
    await page.locator('#low-vision-panel').waitFor();
    assert.equal(await page.locator('#low-vision-label').evaluate(node => node === document.activeElement), true);
  }

  async function checkWidth(page) {
    const result = await page.evaluate(() => ({
      width: innerWidth,
      scrollWidth: document.documentElement.scrollWidth,
      overflowing: [...document.querySelectorAll('main *')].filter(node =>
        node.getBoundingClientRect().right > innerWidth + 1
      ).slice(0, 8).map(node => node.tagName + '.' + node.className),
    }));
    assert.ok(result.scrollWidth <= result.width + 1, JSON.stringify(result));
  }

  try {
    for (const width of [1280, 320]) {
      const context = await newContext(width);
      const page = await context.newPage();
      await page.goto(origin + home.url);
      const notice = page.locator('[data-cookie-notice]');
      await notice.waitFor();
      await notice.getByRole('link').click();
      assert.equal(new URL(page.url()).pathname, cookie.url);
      await page.locator('main a[href="' + privacy.url + '"]').click();
      assert.equal(new URL(page.url()).pathname, privacy.url);
      await page.locator('[data-cookie-dismiss]').click();
      await page.reload();
      await page.waitForFunction(() => !document.querySelector('[data-low-vision-toggle]').hidden);
      assert.equal(await notice.isVisible(), false);
      await activate(page);
      const panel = page.locator('#low-vision-panel');
      const select = name => panel.locator('[name="' + name + '"]');
      await select('size').selectOption('150');
      await select('font').selectOption('serif');
      await select('theme').selectOption('dark');
      await select('images').uncheck();
      await select('rate').selectOption('0.8');
      await select('volume').selectOption('0.5');
      assert.equal(await page.locator('html').evaluate(node => getComputedStyle(node).fontSize), '24px');
      assert.match(await page.locator('h1').evaluate(node => getComputedStyle(node).fontFamily), /Georgia/);
      assert.equal(await page.locator('body').evaluate(node => getComputedStyle(node).backgroundColor), 'rgb(17, 17, 17)');
      await checkWidth(page);

      await panel.locator('[data-read-page]').click();
      const speech = await page.evaluate(() => window.testSpeech.utterances[0]);
      assert.ok(speech.text.trim());
      assert.equal(speech.rate, 0.8);
      assert.equal(speech.volume, 0.5);
      assert.equal(speech.lang, await page.locator('html').getAttribute('lang'));
      await page.evaluate(() => window.testSpeech.utterances[0].onend());
      assert.equal(await page.evaluate(() => window.testSpeech.utterances.length), 2);
      await panel.locator('[data-stop-reading]').click();
      await page.evaluate(() => window.testSpeech.utterances[1].onend());
      assert.equal(await page.evaluate(() => window.testSpeech.utterances.length), 2);
      assert.equal(await page.evaluate(() => window.testSpeech.cancellations), 1);
      await panel.locator('[data-read-page]').click();
      await page.evaluate(() => window.testSpeech.utterances.at(-1).onerror());
      assert.match(await panel.locator('[data-speech-status]').innerText(), /Не удалось/);

      const second = await context.newPage();
      await second.goto(origin + (pages['example-article'] ?? home).url);
      await second.locator('#low-vision-panel').waitFor();
      assert.equal(await second.locator('[name="theme"]').inputValue(), 'dark');
      assert.equal(await second.locator('[name="images"]').isChecked(), false);
      assert.equal(await second.locator('[data-cookie-notice]').isVisible(), false);
      const visual = second.locator('main img, main [data-contact-map]').first();
      if (await visual.count()) assert.equal(await visual.isVisible(), false);
      await checkWidth(second);
      await select('theme').selectOption('yellow');
      await second.waitForFunction(() => document.documentElement.dataset.lowVisionTheme === 'yellow');
      await second.locator('[name="images"]').check();
      await page.waitForFunction(() => !document.documentElement.hasAttribute('data-low-vision-hide-images'));
      if (await visual.count()) assert.equal(await visual.isVisible(), true);
      await panel.locator('[data-low-vision-reset]').click();
      assert.equal(await select('size').inputValue(), '125');
      assert.equal(await select('font').inputValue(), 'sans');
      assert.equal(await select('rate').inputValue(), '1');
      await panel.locator('[data-low-vision-exit]').click();
      assert.equal(await panel.isVisible(), false);
      assert.ok(await page.locator('[data-low-vision-toggle]:focus').count());
      assert.equal(await page.locator('html').evaluate(node => getComputedStyle(node).fontSize), '16px');
      await context.close();
    }
    for (const mode of ['denied', 'corrupt', 'unavailable']) {
      const context = await newContext(1280, mode);
      const page = await context.newPage();
      await page.goto(origin + home.url);
      await page.locator('[data-cookie-dismiss]').click();
      if (mode !== 'corrupt') await activate(page);
      await page.locator('#low-vision-panel').waitFor();
      assert.equal(await page.locator('[name="size"]').inputValue(), '125');
      if (mode === 'unavailable') {
        assert.match(await page.locator('[data-speech-status]').innerText(), /недоступно/);
      }
      await page.locator('[name="theme"]').selectOption('dark');
      await page.locator('[data-low-vision-exit]').click();
      await context.close();
    }
    assert.deepEqual(errors, [], 'Ошибка консоли браузера или загрузки ресурса');
    console.log(JSON.stringify({ ok: true, browser: 'Chromium', contexts, speech: 'mocked' }));
  } finally {
    await browser.close();
  }
}
run().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
