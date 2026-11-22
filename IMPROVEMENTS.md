# The Decoy Nexus — Graphite Command Edition

## Design direction
A restrained, purpose-built defensive-security workstation: graphite surfaces, cool cyan network elements, electric-lime optimization/success states, amber decoy/route indicators, and coral protected-asset/compromise indicators. The network topology remains the primary visual focus. The visual language avoids generic neon gradients and decorative cyber effects.

## Changes in this revision
- Replaced the warm editorial palette with a cohesive dark graphite palette.
- Updated network nodes, labels, route lines, chart labels, controls, and surfaces for dark-theme contrast.
- Changed headings to a compact technical sans-serif hierarchy.
- Preserved the existing simulation and optimization logic, topology editor, import/export workflows, and replay interactions.

## Validation performed
- `python -m pytest -q -p no:cacheprovider`: **33 passed**.
- `xvfb-run -a python gui_smoke_test.py`: **all 16 GUI smoke checks passed**.
- `python -m py_compile *.py`: completed successfully.

Windows-specific visual verification is still required on the target computer, particularly display scaling, font rendering, and window resizing.
