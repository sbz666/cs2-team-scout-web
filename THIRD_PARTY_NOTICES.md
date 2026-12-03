# CS2BZ AI Scout V3.0 第三方声明

本地运行环境为 Python 3.13、Streamlit 1.67.0 和 demoparser2 0.42.2。以下提交号是本次源码审阅快照。Python wheel 的版本单独列示。

| 项目 | 审阅提交 | 许可 | 实际用途 |
| --- | --- | --- | --- |
| [demoparser](https://github.com/LaihoE/demoparser) | 0f587c692e781d9aa4244660025c62d70e86d045 | MIT | 已安装的 demoparser2 0.42.2 为唯一 Demo 解析引擎。parse_header、parse_event、parse_ticks。 |
| [AWPy](https://github.com/pnxenopoulos/awpy) | 3f2a5fcd5b4e5ce37a82c4779ac9ea12ed79763e | MIT | 核对 plot.world_to_pixel 的原点、反向 Y、比例约定。现有地图参数适用于 1024 像素 Mirage 缓存。当前 AWPy 包需要 Python ≥3.11、Polars 2.x，并自带 Rust 解析器，本项目无需安装整包。 |
| [OpenReplay](https://github.com/Jlembry/OpenReplay) | fe4b0769aef2820fbe5d74f3ec200c383d3f6c97 | MIT，含单列第三方及 Valve 素材说明 | 改编 web/public/app.js 中 tickFrameAt 的二分定位，跳过缺失采样。 |
| [CS Demo Manager](https://github.com/akiver/cs-demo-manager) | 67f4e293b616176448a26739611f53889b16d4d1 | MIT | 对照 get-scaled-coordinate-x/y 的基准图像换算。未打包桌面应用或其代码。 |
| [AWPy-data](https://github.com/pnxenopoulos/awpy-data) | f8a79ebf8e71b1000c9398418225182a07469d0d | MIT（代码） | 调研地图构建及多层资源。本次未引入其地图或数据包。 |
| [Plotly.js](https://github.com/plotly/plotly.js) | 6c183750368dece46a024125a9778de45d6a2b01 | MIT | 仅评估。报告使用浏览器 Canvas。 |

demoparser2 的已装直接依赖为 pandas 3.1.1、NumPy 2.5.5、Polars 2.2.0、PyArrow 26.0.1 和 tqdm 4.70.1。Python 依赖继续通过各自的发行包安装，保留其内置声明。HTML 不包含这些库。多场热图使用 Streamlit 运行环境中的 Pillow。Playwright 和 psutil 仅用于本地验收。

## 雷达与比赛数据

本地使用已有 radar_cache/de_mirage_radar_psd.png 和项目 map_zones.py 中的 Mirage 参数。开源代码的 MIT 授权不覆盖游戏美术。本次没有获得额外的雷达公开分发授权。带底图的离线报告供本地查看，公开发布前应核实相应权利。Demo 和由其生成的选手数据留在本机。

## V3.1 本地地图验收

已对照 AWPy-data 2000951 的 map_data.json 核验 Dust II、Mirage 和 Ancient 的原点、比例和图像方向，并使用其中 Nuke、Vertigo 的 Z 轴分层区间。仅在临时目录读取参考图进行朝向检查。Dust II 和 Ancient 运行时读取本机桌面工程已有缓存，素材不随静态网站构建发布。Dust II 和 Mirage 已用本机真实下包坐标校验，Ancient 还未进行真实录像验收。

## Dust II / Mirage illustrated minimaps

Minimaps by [setpos.gg](https://setpos.gg), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The author expressly allows commercial reuse and describes these as illustrations rather than game radar textures. Included files are the unmodified 1024 px dark PNGs. Repository snapshot [ec0913a39b307b808f425b855e8bcbb0d3e0547c](https://github.com/setposgg/cs2-minimaps/tree/ec0913a39b307b808f425b855e8bcbb0d3e0547c). Full license in `licensed_maps/LICENSE`.

| Map | Upstream file | World origin X/Y | Units per pixel | SHA-256 |
| --- | --- | --- | --- | --- |
| Dust II | maps/dust2/dust2-1024.png | -2476 / 3239 | 4.4 | 63c630150c2d85d3701f5c168164d802ab53e6af8d8a3d71eaf224166f2e5b96 |
| Mirage | maps/mirage/mirage-1024.png | -3230 / 1713 | 5.0 | 29ee84f3f5c75ee375d5a368f65556388e9203cdac95416f0ca730ee2480a513 |

Calibration uses a 1024 px square with positive X to the right and positive world Y up. This grant covers the setpos.gg illustrations. Valve radar textures and local radar caches are intentionally excluded from release packages.

## V3.1.1 map compatibility

The setpos.gg source snapshot above was committed on 2026-11-21 UTC. V3.1.1 includes six additional, unmodified dark 1024 px PNGs under the same grant:

| Asset | Upstream directory | SHA-256 |
| --- | --- | --- |
| inferno-1024.png | maps/inferno | 04e1abc05d054c3d2df055676c5dd94412d27d971d90e49cfdf9e267dae4e391 |
| ancient-1024.png | maps/ancient | c411b136581bce466010def09e7518634bbb30ca98e812af9123f597097db16d |
| anubis-1024.png | maps/anubis | 43acca235021f7997d17381752363909d1eab02fc3512a19cbb3e3620aa32570 |
| nuke-1024.png (upper) | maps/nuke | 2b966cb2312b798cf1dac429da62a56977177530e069ee5a728ec2b376588331 |
| cache-1024.png | maps/cache | ead1f3a6b707c06d921d48f1bccac73ffc94bb35692902e47b8668176003175c |
| cobblestone-1024.png | maps/cobblestone | 06eb4eaf0a2350cfd11be5fee1cf6809cb6a79d75998105c297dc4b5243eb197 |

World-to-image calibration was cross-checked against [AWPy-data 2000951](https://github.com/pnxenopoulos/awpy-data/releases/tag/2000951) and the [2026-11-23 CS2 overview definitions](https://cs2opendev.github.io/CS2OpenDev-Docs/maps/). Cobblestone uses engine key `de_cbble` with matching setpos.gg and November overview parameters. Coordinates matching does not establish that every obstacle is unchanged across game patches. See the pinned source and [Valve patch history](https://www.counter-strike.net/news/CS2?l=english).

Nuke lower, Overpass, Train and Vertigo use a calibrated grid because the reviewed drawing set lacks those images. No texture is sampled or traced to construct the grid. Floor assignment uses observed Z and the AWPy-data bounds. Missing Z is omitted from floor-specific plots. Legacy 3D remains an illustrative, non-floor-filtered view. Cobblestone has no dedicated architectural 3D model.


### Verification

Real local demos passed offline heatmap, replay and 3D smoke checks: Ancient (17 rounds), Cache (14), Dust II (15), Inferno (15), Mirage (18) and Nuke (24). The Nuke sample contained 10,198 upper-layer and 2,180 lower-layer player-position observations. Nuke lower was tested on the coordinate grid. Anubis, Cobblestone, Overpass, Train and Vertigo have no matching local real-demo acceptance result. No map geometry or assumed Z is fabricated to fill missing data.

## V3.1.2 research and reuse

- Source 2 Viewer / ValveResourceFormat at `6cb4c32582ba9726d1c1ed9ae554b45001312064` was reviewed. The tool is MIT-licensed and its README expressly excepts game-derived test fixtures. Its code and binaries are not distributed here.
- ValvePython vpk 1.4.0 (MIT) was used as a local, read-only research tool. It is not a runtime dependency. Local CS2 build 2000951 was used to cross-check overview numbers. No Valve textures, map archives or extracted game images are included.
- MurkyYT/cs2-map-icons at `f187cf861fe87e08e4292349904ddebac905fa9a` and ees-q/cs2_radar_map_files at `08bbfbc2dc538b7d84fad8767ef971395cfe97d6` were reviewed as reference indexes. A repository license file was not returned at those revisions. Their radar art is extracted from Valve's game and is not used or fetched by the released report.
- Setpos.gg PNG files remain the unmodified files listed above. The activity and event overlays are rendered separately. See `MAP_SUPPORT_V3.1.2.md` for the map-by-map status.

## 上游许可原文

### demoparser

MIT License

Copyright (c) [year] [fullname]

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

### AWPy

MIT License

Copyright (c) 2020-2026 Peter Xenopoulos

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.


### OpenReplay

MIT License

Copyright (c) 2026 OpenReplay contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

Third-party dependencies have their own licenses. Valve map assets are NOT
included in this distribution and are NOT covered by this license.

