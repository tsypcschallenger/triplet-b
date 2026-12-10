# cities/

City packages built by the Twin from open data (`POST /cities/builds`), one folder per city: `world.json` and `meta.json`.
The Twin container mounts this folder as `TWIN_CITY_DIR` (`/cities`), with the open data cache in `cities/.cache/`.
Packages are not committed: they are rebuilt from OpenStreetMap and Overture Maps, whose licences ask for attribution (kept in each `meta.json`).
