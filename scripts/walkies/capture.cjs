const { chromium } = require('playwright-core')
const fs = require('node:fs/promises')
const path = require('node:path')

async function main() {
  const [sceneFile, frameDir, widthArg, heightArg, framesArg] = process.argv.slice(2)
  const width = Number(widthArg)
  const height = Number(heightArg)
  const scene = JSON.parse(await fs.readFile(sceneFile, 'utf8'))
  const browser = await chromium.launch({
    executablePath: process.env.WALKIES_CHROMIUM || undefined,
    args: ['--disable-gpu'],
  })
  try {
    const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 1, locale: 'en-US' })
    await page.setContent(`<body style="margin:0"><canvas width="${width}" height="${height}"></canvas></body>`)
    await page.addScriptTag({ path: path.join(__dirname, 'art.js') })
    await page.evaluate(({ scene }) => window.setupWalkies(scene), { scene })
    const requested = framesArg.split(',').map(Number)
    for (const frame of requested) {
      const data = await page.evaluate(frame => {
        window.drawWalkies(frame)
        return document.querySelector('canvas').toDataURL('image/png').split(',')[1]
      }, frame)
      await fs.writeFile(path.join(frameDir, `${String(frame).padStart(4, '0')}.png`), Buffer.from(data, 'base64'))
      if ((frame + 1) % 120 === 0) console.log(`Rendered ${frame + 1} frames`)
    }
  } finally {
    await browser.close()
  }
}

main().catch(error => { console.error(error); process.exitCode = 1 })
