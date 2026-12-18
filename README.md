# Panchagarh Himalayan Viewpoint & LOS Observatory

Full-stack scientific Line-of-Sight (LOS) simulator, DEM terrain analyzer, horizon panorama visualizer, live Open-Meteo weather/AOD sync, and community sighting tracker for Panchagarh & Tetulia, Bangladesh.

## Quick Start

```powershell
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Then open: `http://127.0.0.1:8000/`

## Run Tests

```powershell
python -m pytest -v
```
