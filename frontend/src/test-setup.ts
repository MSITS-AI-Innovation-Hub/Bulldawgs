import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'
afterEach(cleanup)
Element.prototype.scrollIntoView = () => {}
// jsdom runs animation frames on a 16 ms timer; run them on the next tick so deferred focus moves land before the next simulated input.
window.requestAnimationFrame = (callback) => window.setTimeout(() => callback(performance.now()), 0)
window.cancelAnimationFrame = (id) => window.clearTimeout(id)
