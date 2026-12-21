// Lies Radar desktop app (Electron shell).
// Opens its own window; the local Python analysis engine runs hidden
// behind it on 127.0.0.1 — the user never sees a browser or an address.
const { app, BrowserWindow, dialog } = require('electron');
const { spawn } = require('child_process');
const http = require('http');
const net = require('net');
const path = require('path');

const ROOT = path.join(__dirname, '..');
let engine = null;
let win = null;

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const port = srv.address().port;
      srv.close(() => resolve(port));
    });
    srv.on('error', reject);
  });
}

function waitForEngine(port, tries = 60) {
  return new Promise((resolve, reject) => {
    const attempt = (n) => {
      const req = http.get({ host: '127.0.0.1', port, path: '/', timeout: 1000 }, (res) => {
        res.resume();
        resolve();
      });
      req.on('error', () => {
        if (n <= 0) reject(new Error('engine did not start'));
        else setTimeout(() => attempt(n - 1), 250);
      });
      req.on('timeout', () => req.destroy());
    };
    attempt(tries);
  });
}

function pythonCommand() {
  // Windows installs usually expose `python` (or the `py` launcher);
  // macOS/Linux expose `python3`.
  return process.platform === 'win32' ? 'python' : 'python3';
}

async function start() {
  const port = await freePort();
  engine = spawn(pythonCommand(), [
    path.join(ROOT, 'scripts', 'serve.py'),
    '--no-browser',
    '--port', String(port),
  ], { cwd: ROOT, stdio: 'ignore' });
  engine.on('error', (err) => {
    dialog.showErrorBox('Lies Radar',
      'Could not start the local analysis engine.\n' +
      'Please make sure Python 3 is installed, then reopen Lies Radar.\n\n' + err.message);
    app.quit();
  });

  win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 680,
    title: 'Lies Radar',
    backgroundColor: '#06222b',
    autoHideMenuBar: true,
    webPreferences: { contextIsolation: true, nodeIntegration: false },
  });

  try {
    await waitForEngine(port);
    await win.loadURL(`http://127.0.0.1:${port}/`);
  } catch (err) {
    dialog.showErrorBox('Lies Radar',
      'The local analysis engine did not start.\n' +
      'Run the setup check once (python3 scripts/setup.py), then reopen Lies Radar.');
    app.quit();
  }
}

app.whenReady().then(start);
app.on('window-all-closed', () => app.quit());
app.on('quit', () => { if (engine) engine.kill(); });
