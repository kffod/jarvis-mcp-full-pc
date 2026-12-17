// electron-builder only logs a notice when an extraResources folder is missing, so an installer without Python
// would build fine and fail on every user's PC. Stop the build instead.
const fs = require('fs');
const path = require('path');

const ARCH = { 1: 'x64', 3: 'arm64' }; // electron-builder's Arch enum
const OS = { win32: 'win', darwin: 'mac', linux: 'linux' };

exports.default = async context => {
  const name = `${OS[context.electronPlatformName]}-${ARCH[context.arch]}`;
  const stamp = path.join(__dirname, '..', '..', 'python-dist', name, 'JARVIS_PYTHON_BUILD');
  if (!fs.existsSync(stamp)) {
    throw new Error(`python-dist/${name} is missing. Run: npm run fetch-python -- --os ${OS[context.electronPlatformName]} --arch ${ARCH[context.arch]}`);
  }
};
