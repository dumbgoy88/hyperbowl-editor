# Prior art (searched 2026-12-03)

**Nobody has published HyperBowl (original PC engine) format work, mod tools or a level editor.** Searched GitHub, Codeberg, ModDB, XeNTaX/ZenHAX/ResHax-style forums, PCGamingWiki.

- Technicat's Unity port: assets were exported to FBX by building the *original source* with an added exporter (which was later lost). Only the Unity C# scripts are public (Codeberg). Nothing about the original formats.
  https://www.gamedeveloper.com/business/hyperbowl-on-the-small-screen-a-portmortem
- Raymonf "HyperBowl unpacked": a DRM-free exe plus a windowed-mode hook. No asset work. https://lucasc.me/post/hyperbowl-arcade-edition-windows-11-patch
- **Asset format = IZware (Nichimen Mirai / N-World) GameExchange 2 ("GX")**, template-driven:
  `.grp` scene list, `.gof` object instances (hierarchy/matrix/material), `.gbf` body geometry,
  `.gmf` materials, `.gaf` animation, `.gcf` camera, `.glf`/`.lgt` lights, `.tpl` templates. ASCII.
  UV origin is upper-left. Versions < 2.02 had bad normals; the game's files say `version 2.02`.
  https://www.okino.com/conv/exp_gx.htm , https://www.okino.com/conv/imp_gx.htm
- No public GX binary spec or SDK. The `levelN.dat` / `common.dat` packs are presumably the engine's compiled form of GX data. Must be reversed from the exe.
