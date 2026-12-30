// The only bridge between the pages and the app: a fixed set of channels, no direct Node access in the UI.
const { contextBridge, ipcRenderer } = require('electron');

const INVOKE = new Set(['state', 'detect', 'get-setup', 'save-setup', 'install', 'list-models', 'test-brain', 'register-mcp', 'claude-sign-in', 'check-update', 'install-update']);

// CSS needs the OS: the macOS traffic lights sit on the left of the title bar, Windows/Linux buttons on the right
window.addEventListener('DOMContentLoaded', () => document.body.classList.add(`os-${process.platform}`));

contextBridge.exposeInMainWorld('jarvis', {
  platform: process.platform,
  on: cb => ipcRenderer.on('engine', (_, ev) => cb(ev)),
  send: cmd => ipcRenderer.send('cmd', cmd),
  invoke: (channel, ...args) => (INVOKE.has(channel) ? ipcRenderer.invoke(channel, ...args) : Promise.reject(new Error('blocked'))),
  prepare: cb => { ipcRenderer.removeAllListeners('prepare-event'); ipcRenderer.on('prepare-event', (_, ev) => cb(ev)); ipcRenderer.send('prepare'); },
  onInstallOutput: cb => { ipcRenderer.removeAllListeners('install-output'); ipcRenderer.on('install-output', (_, t) => cb(t)); },
  openReleases: () => ipcRenderer.send('open-releases'),
  finishSetup: opts => ipcRenderer.send('finish-setup', opts),
  openSetup: () => ipcRenderer.send('open-setup'),
  openPath: p => ipcRenderer.send('open-path', p),
});
