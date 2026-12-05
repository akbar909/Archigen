# ArchiGen

ArchiGen is a final-year project that turns residential design requirements into editable 2D floor plans and interactive, furnished 3D models. Start with a written brief or a guided wizard, review the generated layout, and build a Blender model from the approved design.

![Ground-floor plan and furnished 3D dollhouse view of the same two-storey design](images/5_7_Same_House_2D_3D.png)

## Features

- Generate layouts from a house brief or a wizard that collects plot dimensions, room requirements, and design preferences.
- Review and edit multi-storey plans in a CAD-style editor with measurements, snapping, and layout diagnostics.
- Build a furnished GLB model with Blender and explore it in the browser using orbit and walkthrough controls.
- Save multiple design versions within a project and reopen them for further edits.

## How it works

The React frontend sends the brief to a Flask API. The backend can use Gemini to interpret the request and uses a Python layout engine to normalize and validate the architectural JSON. When you select **Build 3D**, the Blender worker generates a GLB file that the Three.js viewer loads. MongoDB stores user accounts, projects, and versions. The worker can serve generated models locally or upload them to Amazon S3 when configured.

## Local setup

Use Python 3.10 or later, Node.js 22 or later with npm, and a running MongoDB instance or MongoDB Atlas connection. For AI-assisted generation, configure a Gemini API key. For GLB generation, install Blender and start the worker. The commands below use PowerShell and start from the repository root in each terminal.

### 1. Start the Flask API

Create `backend/api.env` with your connection details and a unique JWT secret. The repository ignores this file.

```dotenv
MONGO_URI=mongodb://127.0.0.1:27017
MONGO_DB_NAME=archigen
JWT_SECRET=replace-with-a-long-random-secret
GEMINI_API_KEY=replace-with-your-gemini-api-key
BLENDER_SERVICE_URL=http://localhost:5001
```

```powershell
python -m venv backend/.venv
& ./backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
& ./backend/.venv/Scripts/python.exe backend/app.py
```

The API listens on `http://localhost:7860`. Visit `http://localhost:7860/health` to check that Flask is responding.

### 2. Start the Blender worker

In a second terminal, run the worker using the same Python environment. If `blender` is on your `PATH`, skip the first line. Otherwise, replace the example with the path to your Blender executable.

```powershell
$env:BLENDER_BIN = 'C:\Path\To\Blender\blender.exe'
& ./backend/.venv/Scripts/python.exe blender/worker_server.py
```

Visit `http://localhost:5001/health` to check whether the worker can find Blender. See [Blender worker troubleshooting](docs/blender-worker-troubleshooting.md) for asset and export issues.

### 3. Start the frontend

In a third terminal, install the locked dependencies and start Vite.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open `http://localhost:5173`. Vite forwards API requests to Flask on port `7860`.

## Try it

1. Register or sign in and create a project.
2. Enter a house brief or use the home design wizard. For example, request a single-storey house on a 30 × 50 ft plot with two bedrooms, a kitchen, a living room, and one bathroom.
3. Review the generated floor plan, make any edits, and address validation errors.
4. Select **Build 3D** and open the viewer when the model is ready.

## Tests and documentation

Run the existing backend and frontend unit suites from the repository root.

```powershell
& ./backend/.venv/Scripts/python.exe -B -m unittest discover -s backend/tests
node --test frontend/src/utils/*.test.mjs frontend/tests/*.test.mjs
```

| Path | Contents |
| --- | --- |
| [`frontend/`](frontend/) | React app, floor-plan editor, and 3D viewer |
| [`backend/`](backend/) | Flask API, authentication, layout generation, and validation |
| [`blender/`](blender/) | Headless worker, procedural modeling scripts, and asset metadata |
| [`docs/`](docs/) | [2D editor](docs/2d-design-editor.md), [stair generation](docs/stair-generation.md), and [worker troubleshooting](docs/blender-worker-troubleshooting.md) |
| [`images/`](images/) | [Example plans, models, and thesis results](images/README.md) |
