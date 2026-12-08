// `make run`: the browser only needs port 3000. Vite passes /api on to the backend on 5050, so the same setup
// works on a laptop, in a local devcontainer and in a Codespace (whose forwarded hosts end in .app.github.dev).
import base from './vite.config.ts';

export default {
    ...base,
    server: {
        ...base.server,
        open: false,
        host: true,
        allowedHosts: ['.app.github.dev'],
        proxy: { '/api': 'http://localhost:5050' },
    },
};
