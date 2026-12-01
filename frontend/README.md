# React + Vite

API requests use `/api` on the frontend's host by default. During development,
Vite forwards `/api` and `/health` to the backend at `http://127.0.0.1:7860`.
Run the backend on the same machine as Vite; this also supports opening the
frontend from another device on the LAN without hardcoding a Wi-Fi IP address.

For a separately hosted API, set `VITE_API_BASE_URL` in `frontend/.env.local`
(for example, `VITE_API_BASE_URL=https://akbar909-archigen.hf.space/api`), then
restart Vite or rebuild. Production hosting must forward `/api` to the backend
or set this variable before building.

This template provides a minimal setup to get React working in Vite with HMR and some ESLint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react/README.md) uses [Babel](https://babeljs.io/) for Fast Refresh
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react-swc) uses [SWC](https://swc.rs/) for Fast Refresh
