// Stand-in for full-pc-mcp-app/preload.js: same window.jarvis shape, data from the capture script, nothing runs.
const { contextBridge } = require('electron');
const data = JSON.parse(Buffer.from(process.argv.find(a => a.startsWith('--shot=')).slice(7), 'base64').toString());
let listener = null;
window.addEventListener('DOMContentLoaded', () => document.body.classList.add('os-win32'));
contextBridge.exposeInMainWorld('jarvis', {
  platform: 'win32',
  on: cb => { listener = cb; },
  send: () => {},
  invoke: async (channel, args) => {
    if (channel === 'test-brain') return data.test || { ok: true, tools: true, text: 'Ready.' };
    return data[channel] ?? {};
  },
  prepare: () => {}, onInstallOutput: () => {}, finishSetup: () => {}, openSetup: () => {}, openPath: () => {},
});
contextBridge.exposeInMainWorld('__emit', ev => listener && listener(ev));
