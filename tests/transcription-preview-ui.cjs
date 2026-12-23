const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs/promises');
const path = require('node:path');
const readline = require('node:readline');
const { chromium } = require(process.env.ORP_TEST_PLAYWRIGHT || 'playwright');

const root = path.resolve(__dirname, '..');
const python = process.env.ORP_TEST_PYTHON || 'python';

function service(name, environment = {}) {
    const processHandle = spawn(python, ['-u', path.join(__dirname, name)], {
        cwd: root, env: { ...process.env, ...environment }, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true,
    });
    let stderr = '';
    processHandle.stderr.on('data', data => { stderr += data; });
    return new Promise((resolve, reject) => {
        const reader = readline.createInterface({ input: processHandle.stdout });
        reader.once('line', line => {
            reader.close();
            resolve({ processHandle, port: Number(line) });
        });
        processHandle.once('error', reject);
        processHandle.once('exit', code => reject(new Error(`${name} exited with ${code}: ${stderr}`)));
    });
}

async function downloadPdf(page, savePath) {
    const downloaded = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Скачать в PDF' }).click();
    const file = await downloaded;
    const data = await fs.readFile(await file.path());
    assert.equal(data.subarray(0, 4).toString(), '%PDF');
    if (savePath) await file.saveAs(savePath);
}

(async () => {
    let worker, orp, browser;
    try {
        worker = await service('transcription_fixture.py');
        orp = await service('fixture_server.py', { ORP_TRANSCRIPTION_BACKEND: `http://127.0.0.1:${worker.port}` });
        const base = `http://127.0.0.1:${orp.port}`;
        browser = await chromium.launch({ executablePath: process.env.ORP_TEST_CHROME });
        const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
        await page.goto(base);
        await page.getByLabel('Логин', { exact: true }).fill('integration');
        await page.getByLabel('Пароль', { exact: true }).fill('Integration_test_2026');
        await page.getByRole('button', { name: 'Войти', exact: true }).click();
        await page.getByRole('heading', { name: 'Добрый день!' }).waitFor();
        await page.goto(`${base}/transcription/`);
        await page.getByRole('button', { name: 'Добавить участника' }).click();
        const first = page.getByRole('group', { name: 'Участник 1' });
        await first.getByLabel('ФИО').fill('Алексей Тестов');
        await first.getByLabel('Должность').fill('Руководитель');
        await first.getByLabel('Подразделение / модуль').fill('Модуль аналитики');
        await first.getByLabel('Организация').fill('ОРП');
        let allowProtocol;
        const protocolGate = new Promise(resolve => { allowProtocol = resolve; });
        await page.route(url => url.pathname.endsWith('/protocol'), async route => {
            await protocolGate;
            await route.continue();
        });
        await page.locator('#file-input').setInputFiles({
            name: 'PDF preview verification.mp3', mimeType: 'audio/mpeg', buffer: Buffer.from('test-only'),
        });

        const canvas = page.locator('#pdf-canvas');
        const download = page.getByRole('button', { name: 'Скачать в PDF' });
        const participantsStatus = page.locator('#participants-status');
        await participantsStatus.getByText('Список участников сохранён.').waitFor();
        await page.getByRole('button', { name: 'Открыть текст' }).click();
        assert.equal(await page.locator('#transcript').isVisible(), true);
        await page.getByRole('button', { name: 'Добавить участника' }).click();
        const second = page.getByRole('group', { name: 'Участник 2' });
        await second.getByLabel('ФИО').fill('Мария Тестова');
        await page.getByRole('button', { name: 'Сохранить участников' }).click();
        await participantsStatus.getByText('Список участников сохранён.').waitFor();
        allowProtocol();
        await page.locator('#pdf-canvas[data-ready]').waitFor();
        assert.match(await page.locator('#guide-text').textContent(), /Что обсудили/);
        await page.getByRole('button', { name: 'К разделу' }).click();
        assert.equal(await page.evaluate(() => document.activeElement.textContent), 'Подтвердить');
        const discussion = page.locator('[data-section="discussion"]');
        await discussion.getByText('Фрагменты и время', { exact: true }).click();
        await discussion.getByText('00:00:12 - 00:00:32', { exact: true }).waitFor();
        assert.equal(await page.locator('#preview-badge').textContent(), 'Черновик');
        assert.match(await page.locator('#pdf-download-hint').textContent(), /0 из 3/);
        assert.equal(await download.isDisabled(), true);

        const artifacts = path.join(__dirname, 'artifacts');
        await fs.mkdir(artifacts, { recursive: true });
        await page.locator('.preview-column').screenshot({ path: path.join(artifacts, 'pdf-preview-draft.png') });
        await canvas.dblclick();
        const dialog = page.getByRole('dialog', { name: 'Предпросмотр PDF' });
        await dialog.waitFor();
        assert.ok((await dialog.boundingBox()).height > 700);
        assert.equal(await page.locator('#pdf-rendered-home canvas').count(), 0);
        assert.equal(await dialog.locator('#pdf-canvas').count(), 1);
        await page.screenshot({path: path.join(artifacts, 'pdf-preview-expanded.png')});
        await page.keyboard.press('Escape');
        await dialog.waitFor({state:'hidden'});
        await page.locator('#pdf-rendered-home canvas').waitFor();
        await page.getByRole('button', { name: 'Развернуть' }).click();
        await dialog.waitFor();
        await dialog.getByRole('button', { name: 'Закрыть' }).click();
        await dialog.waitFor({state:'hidden'});

        for (const key of ['discussion', 'decisions', 'tasks']) {
            const section = page.locator(`[data-section="${key}"]`);
            await section.getByRole('button', { name: 'Подтвердить', exact: true }).click();
            await section.getByText('Подтверждено', { exact: true }).waitFor();
        }
        await download.waitFor();
        await page.waitForFunction(() => !document.getElementById('download-pdf').disabled);
        await page.locator('#pdf-canvas[data-ready]').waitFor();
        assert.equal(await page.locator('#preview-badge').isVisible(), false);
        assert.equal(await canvas.isVisible(), true);
        assert.equal(await page.locator('#guide-title').textContent(), 'Итоговый PDF готов');
        await downloadPdf(page, path.join(artifacts, 'pdf-preview-final.pdf'));

        const previousRevision = await canvas.getAttribute('data-ready');
        await second.getByLabel('Должность').fill('Аналитик');
        assert.equal(await download.isDisabled(), true);
        await page.getByRole('button', { name: 'Сохранить участников' }).click();
        await page.locator(`#pdf-canvas[data-ready="${Number(previousRevision) + 1}"]`).waitFor();
        assert.equal(await page.getByText('Подтверждено', { exact: true }).count(), 3);
        await downloadPdf(page, path.join(artifacts, 'pdf-preview-final.pdf'));

        const pdfModule = url => url.pathname.endsWith('/vendor/pdf.min.mjs');
        await page.route(pdfModule, route => route.abort());
        await page.reload();
        await page.locator('#retry-pdf').waitFor();
        assert.equal(await first.getByLabel('ФИО').inputValue(), 'Алексей Тестов');
        assert.equal(await second.getByLabel('Должность').inputValue(), 'Аналитик');
        assert.equal(await canvas.isVisible(), false);
        assert.equal(await download.isDisabled(), false);
        await downloadPdf(page);
        await page.unroute(pdfModule);
        await page.locator('#retry-pdf').click();
        await page.locator(`#pdf-canvas[data-ready="${Number(previousRevision) + 1}"]`).waitFor();
        console.log('Participant persistence, draft preview, confirmation gate, final PDF, module failure and retry passed.');
    } finally {
        if (browser) await browser.close();
        orp?.processHandle.kill();
        worker?.processHandle.kill();
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
