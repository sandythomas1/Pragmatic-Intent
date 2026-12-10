// Records the study's demo app (http://127.0.0.1:7860) for the class video: a random L2/indirect
// test draw, then three made-up inputs on the live tab. Writes outputs/demo/video/app-raw.webm
// (git-ignored); scripts/demo_video/make-app-video.sh then builds the MP4.
//
// Needs: the demo app running (README Quick start, step 3), Node 18+, and Playwright:
//   npm install --no-save playwright-core && npx playwright install chromium
// Usage, from the repository root:
//   node scripts/demo_video/record-app.js            record
//   node scripts/demo_video/record-app.js --dry-run  same flow, screenshots only, no video
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright-core');

const APP_URL = 'http://127.0.0.1:7860';
const SIZE = { width: 1536, height: 864 };
const OUT = path.resolve(__dirname, '..', '..', 'outputs', 'demo', 'video');
const DRY_RUN = process.argv.includes('--dry-run');

const pause = (page, ms) => page.waitForTimeout(ms);

async function caption(page, text) {
  await page.evaluate((message) => {
    let box = document.getElementById('demo-caption');
    if (!box) {
      box = document.createElement('div');
      box.id = 'demo-caption';
      Object.assign(box.style, {
        position: 'fixed', left: '24px', bottom: '24px', zIndex: 9999, maxWidth: '760px',
        padding: '12px 18px', borderRadius: '10px', background: 'rgba(15, 59, 69, 0.94)', color: '#fff',
        font: '600 20px/1.35 "Segoe UI", sans-serif', boxShadow: '0 6px 24px rgba(0,0,0,.25)',
        transition: 'opacity .25s',
      });
      document.body.appendChild(box);
    }
    box.style.opacity = message ? '1' : '0';
    if (message) box.textContent = message;
  }, text);
}

async function chooseOption(page, label, option) {
  await page.getByLabel(label, { exact: true }).click();
  await pause(page, 400);
  await page.getByRole('option', { name: option, exact: true }).click();
  await pause(page, 600);
}

async function scrollBy(page, pixels, steps = 12) {
  for (let i = 0; i < steps; i += 1) {
    await page.mouse.wheel(0, pixels / steps);
    await pause(page, 60);
  }
}

async function interpret(page, shot) {
  await page.getByRole('button', { name: 'Interpret, without and with context' }).click();
  // Gradio greys out the previous answer and shows "processing | ..." until the new one arrives.
  const busy = page.getByText(/processing \|/).first();
  await busy.waitFor({ state: 'visible', timeout: 5000 }).catch(() => {});
  await busy.waitFor({ state: 'hidden', timeout: 60000 });
  await page.getByText('With the earlier turns').first().waitFor({ timeout: 10000 });
  await pause(page, 500);
  await page.getByText('With the earlier turns').first().scrollIntoViewIfNeeded();
  await scrollBy(page, 140, 6);
  if (shot) await page.screenshot({ path: path.join(OUT, shot) });
}

async function typeContext(page, earlier, now) {
  const earlierBox = page.getByLabel("Earlier turns (one per line, starting 'User:' or 'System:')");
  const nowBox = page.getByLabel('What the user says now');
  await earlierBox.fill('');
  await nowBox.fill('');
  await earlierBox.pressSequentially(earlier, { delay: 22 });
  await pause(page, 300);
  await nowBox.pressSequentially(now, { delay: 35 });
  await pause(page, 600);
}

async function run(page) {
  await page.goto(APP_URL, { waitUntil: 'networkidle' });
  await pause(page, 1500);

  // Part A: replay of real saved test predictions.
  await caption(page, 'Part 1 · Real held-out test examples and saved predictions. The draw is random.');
  await pause(page, 2500);
  await chooseOption(page, 'Rule-based indirectness level', 'L2');
  await chooseOption(page, 'Written as', 'indirect');
  await page.getByRole('button', { name: /Draw an example/ }).click();
  await page.locator('table').first().waitFor({ timeout: 30000 });
  await pause(page, 2500);
  await caption(page, 'Same sentence under four contexts: none, one turn, full history, another dialogue (control).');
  await scrollBy(page, 420);
  await pause(page, 6500);
  await caption(page, 'Detection is almost always right; the exact reading is the hard part.');
  await scrollBy(page, 260);
  await pause(page, 6000);
  if (DRY_RUN) await page.screenshot({ path: path.join(OUT, 'dry-replay.png') });
  await scrollBy(page, -800);
  await pause(page, 800);

  // Part B: live tab with made-up inputs and the frozen prompt.
  await caption(page, 'Part 2 · Live: Qwen2.5-7B with the frozen prompt, on new made-up sentences.');
  await page.getByRole('tab', { name: 'Try your own' }).click();
  await pause(page, 2500);
  await typeContext(page,
    'User: I need a train to Cambridge on Friday.\nSystem: How many tickets would you like?',
    "It's just me and my sister.");
  await caption(page, 'Context helps: the history should turn this into a train booking.');
  await interpret(page, DRY_RUN ? 'dry-sister.png' : null);
  await pause(page, 6500);

  await page.mouse.wheel(0, -2000);
  await pause(page, 600);
  await caption(page, 'Where it breaks: the user says the 11:15 is cutting it too fine.');
  await chooseOption(page, 'Start from a made-up scenario (or type your own)', 'Indirect: running late for a meeting');
  await pause(page, 2500);
  await interpret(page, DRY_RUN ? 'dry-late.png' : null);
  await caption(page, 'With context it picks the 11:15, the train just rejected. The right answer is the 9:15.');
  await pause(page, 7000);

  await page.mouse.wheel(0, -2000);
  await pause(page, 600);
  await caption(page, "Where it breaks again: resolving 'the pricier one'.");
  await chooseOption(page, 'Start from a made-up scenario (or type your own)', "Context-dependent: 'that one'");
  await pause(page, 2500);
  await interpret(page, DRY_RUN ? 'dry-pricier.png' : null);
  await caption(page, 'It notices the request but puts the description in the phone slot instead of naming Midsummer House.');
  await pause(page, 7000);
  await caption(page, '');
  await pause(page, 800);
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({
      viewport: SIZE,
      ...(DRY_RUN ? {} : { recordVideo: { dir: OUT, size: SIZE } }),
    });
    const page = await context.newPage();
    await run(page);
    const video = page.video();
    await context.close();
    if (video) {
      const target = path.join(OUT, 'app-raw.webm');
      fs.renameSync(await video.path(), target);
      console.log(`Recorded ${target}`);
    } else {
      console.log(`Dry run finished; screenshots in ${OUT}`);
    }
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
