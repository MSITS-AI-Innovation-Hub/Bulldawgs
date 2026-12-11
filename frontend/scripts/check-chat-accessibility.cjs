const assert = require('node:assert/strict')
const { chromium } = require('playwright')
const axe = require('axe-core')
const client_id = process.env.VITE_COGNITO_CLIENT_ID || 'example-client-id'

const origin = process.env.APP_TEST_ORIGIN || 'http://127.0.0.1:5173'
const chat = { id: 'synthetic', title: 'Sample conversation' }
const makeTurn = (id, question, answer = 'Sample evidence.\n'.repeat(18)) => ({
  id, chatId: chat.id, request: { question, division: 'all', mode: 'answer' },
  response: { answer, status: 'answered', generated: true, citations: [], draft: true },
})

function luminance(rgb) {
  return rgb.match(/\d+/g).slice(0, 3).map((value) => {
    const channel = Number(value) / 255
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
  }).reduce((sum, channel, index) => sum + channel * [0.2126, 0.7152, 0.0722][index], 0)
}

async function main() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 } })
    const prefix = 'CognitoIdentityServiceProvider.' + client_id
    const now = Math.floor(Date.now() / 1000)
    const token = 'e30.' + Buffer.from(JSON.stringify({ iat: now, exp: now + 3600, sub: 'synthetic' })).toString('base64url') + '.mock'
    const turns = Array.from({ length: 10 }, (_, index) => makeTurn(`turn-${index}`, `Question ${index}`))
    let releaseReply
    const holdReply = new Promise((resolve) => { releaseReply = resolve })
    await page.addInitScript(({ prefix, token }) => {
      sessionStorage.setItem(prefix + '.LastAuthUser', 'synthetic')
      sessionStorage.setItem(prefix + '.synthetic.accessToken', token)
      sessionStorage.setItem(prefix + '.synthetic.clockDrift', '0')
    }, { prefix, token })
    await page.route('**/*', async (route) => {
      const request = route.request()
      const url = request.url()
      if (url.startsWith(origin + '/')) return route.continue()
      if (url.endsWith('/history/list')) return route.fulfill({ json: { chats: [chat], cursor: null } })
      if (url.endsWith('/history/get')) {
        const older = request.postDataJSON().cursor
        return route.fulfill({ json: { turns: older ? [makeTurn('older', 'Older question')] : turns, cursor: older ? null : 'older' } })
      }
      if (url.endsWith('/history/turn')) {
        const { turnId, request: prompt } = request.postDataJSON()
        await holdReply
        return route.fulfill({ json: { turn: makeTurn(turnId, prompt.question, 'Final reply.') } })
      }
      return route.abort()
    })

    const transcript = page.getByRole('region', { name: 'Messages' })
    const composer = page.getByRole('textbox', { name: 'Your question' })
    const send = page.getByRole('button', { name: 'Send message' })
    const opened = page.getByRole('button', { name: chat.title, exact: true })
    const rootOverflow = () => page.evaluate(() => {
      const root = document.scrollingElement
      return [root.scrollWidth - root.clientWidth, root.scrollHeight - root.clientHeight, root.scrollTop]
    })

    for (const [width, height] of [[1280, 720], [320, 650], [640, 360], [320, 360]]) {
      await page.setViewportSize({ width, height })
      await page.goto(origin + '/chat')
      await opened.waitFor()
      assert.deepEqual(await rootOverflow(), [0, 0, 0], `Empty Chat overflows at ${width} × ${height}`)
      await opened.click()
      await page.getByText('Question 9', { exact: true }).waitFor()
      const viewport = height <= 480 ? page.getByRole('region', { name: 'Chat', exact: true }) : transcript
      assert(await viewport.evaluate((element) => element.scrollHeight > element.clientHeight))
      assert(await transcript.evaluate((element) => getComputedStyle(element).overflowY) === (height <= 480 ? 'visible' : 'auto'))
      await transcript.focus()
      await page.keyboard.press('Home')
      await page.waitForFunction(() => {
        const transcript = document.querySelector('.message-scroll')
        const viewport = getComputedStyle(transcript).overflowY === 'visible' ? transcript.parentElement : transcript
        return viewport.scrollTop === 0
      })
      await composer.focus()
      await page.keyboard.press('Tab')
      await page.keyboard.press('Tab')
      assert(await send.evaluate((element) => element === document.activeElement))
      assert.deepEqual(await rootOverflow(), [0, 0, 0], `Long Chat overflows at ${width} × ${height}`)
    }

    await page.setViewportSize({ width: 1280, height: 720 })
    await transcript.evaluate((element) => { element.scrollTop = 0 })
    const first = page.getByText('Question 0', { exact: true })
    const before = (await first.boundingBox()).y
    await page.getByRole('button', { name: 'Load older messages' }).press('Enter')
    await page.getByText('Older question', { exact: true }).waitFor({ state: 'attached' })
    assert(Math.abs((await first.boundingBox()).y - before) < 2, 'Older messages moved the current reading position')

    await composer.fill('Follow-up prompt')
    await composer.press('Enter')
    await page.getByText('Follow-up prompt', { exact: true }).waitFor({ state: 'attached' })
    await transcript.evaluate((element) => new Promise((resolve) => {
      element.addEventListener('scroll', () => requestAnimationFrame(resolve), { once: true })
      element.scrollTop = 70
    }))
    releaseReply()
    await page.getByText('Final reply.', { exact: true }).waitFor({ state: 'attached' })
    assert.equal(await transcript.evaluate((element) => element.scrollTop), 70)

    await transcript.evaluate((element) => new Promise((resolve) => {
      element.addEventListener('scroll', () => requestAnimationFrame(resolve), { once: true })
      element.scrollTop = element.scrollHeight
    }))
    await composer.fill('Follow from the bottom')
    await composer.press('Enter')
    await page.getByRole('article')
      .filter({ hasText: 'Follow from the bottom' })
      .getByText('Final reply.', { exact: true }).waitFor({ state: 'attached' })
    await page.waitForFunction(() => {
      const viewport = document.querySelector('.message-scroll')
      return viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop <= 1
    })

    await composer.press('Enter')
    await page.getByRole('alert').getByText(/Enter a question/).waitFor()
    await page.addScriptTag({ content: axe.source })
    const audit = await page.evaluate(() => window.axe.run({
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    }))
    assert.deepEqual(audit.violations.map(({ id, nodes }) => [id, nodes.map(({ target }) => target)]), [])
    console.log('Chat scroll, keyboard composer access, reading position, and populated/error-state axe checks passed.')

    await page.goto(origin + '/design-system')
    await page.getByRole('heading', { name: 'Design system', exact: true }).waitFor()
    await page.addScriptTag({ content: axe.source })
    const contrast = await page.evaluate(() => window.axe.run({
      runOnly: { type: 'rule', values: ['color-contrast'] },
    }))
    assert.deepEqual(contrast.violations.map(({ id, nodes }) => [id, nodes.map(({ target }) => target)]), [])
    const needsReview = contrast.incomplete.flatMap(({ nodes }) => nodes.map(({ target }) => target.join(' ')))
    assert.deepEqual(needsReview.filter((target) => target !== '#design-division'), [])
    // Axe cannot resolve contrast against the custom select chevron.
    const selectColors = await page.locator('#design-division').evaluate((element) => {
      const style = getComputedStyle(element)
      return [style.color, style.backgroundColor]
    })
    const [light, dark] = selectColors.map(luminance).sort((a, b) => b - a)
    const ratio = (light + 0.05) / (dark + 0.05)
    assert(ratio >= 4.5)
    console.log(`Design system select text: ${ratio.toFixed(2)}:1 contrast against the input background.`)
  } finally {
    await browser.close()
  }
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
