# FluffyMonsterPet · 实时 3D 毛绒小怪兽互动宠物

一款融合 **Blender 离线电影级毛绒雕刻/精细绑骨管线** 与 **60 FPS WebGL2（Three.js）实时可拨动毛绒渲染** 的 3D 互动电子宠物项目，同时包含 **Android（Kotlin + Google Filament）** 原生客户端原型。

<p align="center">
  <img src="assets/tripo/round_apose/plush_portrait/full.png" alt="参考图与 Blender Cycles 离线毛绒渲染对比" width="92%" />
</p>

<p align="center">
  <img src="assets/tripo/round_apose/plush_portrait/poses.png" alt="正面、35° 面部特写与歪头挥手效果" width="92%" />
</p>

---

## 核心特性

### 1. 60 FPS 实时毛绒与棚拍光影（`web-studio/`）
- **155,000 根数据驱动分层绒毛**：每根为 4 段平滑弯曲锥形丝（42% 底绒 / 50.8% 主毛 / 7.2% 长针毛），直接读取模型导出的 `_FUR_DATA`（毛长、48 采样双半径烘焙 AO、抬升、粗糙度）与 `_FUR_FLOW`（Cycles 同款分区毛流），实现**双角严格 0 毛发覆盖**。
- **Blender Cycles 同款光照与质感**：采用 `THREE.AgXToneMapping`、右上方 `44°/50°` 棚拍主光、双侧轮廓光、`0.57` 身体法线混合、Kajiya-Kay / Marschner 绒毛高光与 19% 逆光透射，底皮按粗糙度区分湿润粉鼻头、米白螺旋双角与微粒绒面内耳。
- **实时物理与多部位交互**：
  - 支持在 360° 任意视角下直接**拖拽表面实时拨动绒毛**（基于实时蒙皮三角面射线拾取 + 相机空间向量投影）、环境微风与二阶弹簧运动惯性；
  - 支持**轻点头部/肚皮**即时互动（点肚皮挠痒大笑、点脑袋惊讶弹跳、委屈时轻点安慰破涕为笑、探头时轻点触发发现并走入中央）；
  - **温润奶油陶瓷毛玻璃 UI**：定制圆润 SVG 图标、随情绪联动的主题色、浮动玻璃底座 +「更多」弹出面板、`抚摸 / 旋转` 分段切换、纯净欣赏隐藏 HUD 模式与轻量微粒子反馈。

### 2. Blender 54 骨骼猫系精细绑定与自然表情（`scripts/` & `assets/blender/`）
- **Tripo + Blender 混合精细骨架**（[fluffy_monster_cat_rig.blend](assets/blender/fluffy_monster_cat_rig.blend)）：54 根变形骨（含 `Neck`、`Clavicle_L/R`、3 段猫耳、3 段问号猫尾、14 根解剖级面部骨）+ 7 个 IK/注视控制器（`IK_Foot`、`Pole_Knee`、`EyeTarget`），严格 4 骨骼归一化权重，0 四元数翻转。
- **11 套真实猫系动作与无缝循环**：
  - 响应全宽高比屏幕左边缘的**无假墙探头入场**（先探头+小爪子 → 走进中央招爪）；
  - 猫系招财猫式招爪打招呼、标志性软塌**飞机耳**委屈落泪、**猫咪慢眨眼**呼噜踩奶、嗅闻咬合+鼓腮咀嚼喂零食、挠痒打滚、戳一下惊讶弹跳、安慰治愈与多态待机。
- **零双层嘴动态表情系统**：嘴周 4 倍局部细分 + 60 轮拉普拉斯抚平微笑沟槽并导出法线形态键，配合 4 通道 `_MOUTH_EMOTE` 与张嘴洞内毛发实时收隐，彻底消除非微笑状态下的残留笑纹与贴片感；同时支持情绪驱动的**猫咪瞳孔缩放**。

### 3. Android 原生客户端原型（`android-app/`）
- 基于 Kotlin 与 **Google Filament** 引擎，包含自定义编译的 `.filamat` 壳层毛发（Shell Fur）、湿润眼球、泪滴与接触阴影材质及情绪状态机（`EmotionEngine` / `AnimationController`）。

---

## 快速开始

### 启动 Web Studio 实时互动工作室

前提：已安装 Node.js 与 Python 3。

```bash
cd web-studio
npm install
python3 -m http.server 8327 --bind 127.0.0.1
```

在浏览器中打开：
- **实时互动工作室**：`http://127.0.0.1:8327/`
- **六组视角对比画廊**：`http://127.0.0.1:8327/compare.html`

> 支持 URL 快捷直达动作：`?pose=intro`、`?pose=happy`、`?pose=peek`、`?pose=wave`、`?pose=sad`、`?pose=pet`、`?pose=feed`、`?pose=tickle`、`?pose=poke`、`?pose=comfort`、`?pose=closeup`。

### 从 Blender 重新导出实时 GLB（可选）

如果你在本地保留了离线高模 `assets/tripo/round_apose/plush_portrait/round_plush.blend` 并安装了 Blender 5.2+，可在项目根目录运行：

```bash
/Applications/Blender.app/Contents/MacOS/Blender \
  --factory-startup -b --python-exit-code 1 \
  -P scripts/export_round_web.py
```

该脚本会自动生成/更新：
- 可编辑精细绑定源文件：`assets/blender/fluffy_monster_cat_rig.blend`
- Web Studio 运行时模型：`web-studio/assets/fluffy_monster_round.glb`

### 构建 Android 原生端原型（可选）

```bash
cd android-app
./gradlew assembleDebug
```

---

## 目录结构

```text
FluffyMonsterPet/
├── web-studio/                         # Three.js / WebGL2 实时毛绒互动工作室（60 FPS）
│   ├── index.html                      # 奶油陶瓷毛玻璃互动界面
│   ├── compare.html                    # 六组参考图 vs WebGL2 对比画廊
│   ├── src/
│   │   ├── app.js                      # 场景、镜头、状态机、触摸/点击/轨道交互与微粒子
│   │   ├── groom.js                    # 数据驱动 155k 根分层毛发生成与实时蒙皮射线拾取
│   │   ├── furShader.js                # Cycles 同款毛发/底皮着色器与口腔内动态收毛
│   │   └── face.js                     # 双窗高光琥珀眼球、瞳孔缩放、晶莹泪滴与动态嘴型
│   └── assets/
│       └── fluffy_monster_round.glb    # 54 骨骼 + 11 套猫系动画运行时模型
├── scripts/                            # Blender 离线雕刻、Cycles 毛发、布光与 GLB 导出脚本
│   ├── export_round_web.py             # 核心：Tripo+Blender 精细绑骨、AO 烘焙与实时 GLB 导出
│   ├── build_round_plush.py            # 82.8 万根 Cycles 分层毛发与基础绑定
│   ├── sculpt_plush_face.py            # 带毛发面部五官精修
│   ├── light_plush_portrait.py         # 棚拍主光与毛发表面法线受光调整
│   └── check_plush_horns.py            # 全动画帧双角零毛发穿模自动校验
├── assets/
│   ├── blender/
│   │   ├── fluffy_monster_cat_rig.blend # 可直接打开微调的 54 骨骼 + IK/注视控制器精绑工程
│   │   ├── SCULPT.md                   # 高模迭代、毛发与布光完整记录
│   │   ├── CAT_RIG_MOTION_SPEC.md      # 猫系生物力学、面部精细绑骨与动作表情规范
│   │   └── MOTION_EXPRESSION_SPEC.md   # 动作节奏与动态嘴型技术规范
│   ├── renders/                        # 参考图与验证渲染图
│   └── tripo/                          # 造型基准图、对比图与离线雕刻迭代（超大 .blend 已在 .gitignore 中排除）
├── materials/                          # Filament `.mat` 材质源码
├── refs_opensource/                    # 开源 Shell Fur / Marschner 着色器参考
└── android-app/                        # Kotlin + Google Filament 原生 Android 宠物应用原型
```

---

## 技术文档与说明

- 离线雕刻、毛发与布光演进记录：[assets/blender/SCULPT.md](assets/blender/SCULPT.md)
- 猫系精细绑骨与动作表情规范：[assets/blender/CAT_RIG_MOTION_SPEC.md](assets/blender/CAT_RIG_MOTION_SPEC.md)
- 开源动作与动态嘴型架构规范：[assets/blender/MOTION_EXPRESSION_SPEC.md](assets/blender/MOTION_EXPRESSION_SPEC.md)
- **大文件说明**：超过 GitHub 单文件上限的离线高模中间 `.blend` 文件（单个 60–192 MB）与 `tools/` 本地工具包已在 `.gitignore` 中排除；仓库直接保留了完整的 Web Studio 运行时资产（`fluffy_monster_round.glb`）和可编辑精绑工程（`fluffy_monster_cat_rig.blend`），克隆后即可直接运行预览。
