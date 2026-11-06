# 2. Blender Lab MCP add-on instead of the third-party Blender MCP

Status: accepted, 2026-11-06.

The plan assumed the third-party Blender MCP (22 tools, Poly Haven, Hyper3D). The add-on installed is Blender Lab's official one (1.0.3, GPL-3.0-or-later, needs Blender 5.1+). It runs Python over a local socket and has no Poly Haven or Hyper3D tools in the add-on itself, so those assets are fetched by script and logged in `LICENSES.yaml`. `tools/blender/send.py` is the client. The add-on's own "weak sandbox" states it is not a security boundary, so the localhost and save-first rules still apply.
