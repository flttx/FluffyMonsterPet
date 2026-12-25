# 毛绒小怪兽模型

## Tripo 圆脸版 · 面部明暗与毛发受光

[Blender 源文件](../tripo/round_apose/plush_portrait/round_plush.blend) · [面部对比](../tripo/round_apose/plush_portrait/comparison.png) · [全身对比](../tripo/round_apose/plush_portrait/full.png) · [明暗对比](../tripo/round_apose/plush_portrait/values.png) · [正面原图](../tripo/round_apose/plush_portrait/portrait.png) · [35° 特写](../tripo/round_apose/plush_portrait/angle.png) · [挥手](../tripo/round_apose/plush_portrait/wave.png) · [面部 EXR](../tripo/round_apose/plush_portrait/face.exr) · [灯光检查数据](../tripo/round_apose/plush_portrait/lighting_review.json)

本版读取下方的面部精修文件，保留几何、绑定和相机。采用 [Scenario Labs 灯光技能](https://github.com/scenario-labs/skills/tree/208936255772598e9e64f83a5f6873ea882c474f/skills/dcc/blender/scenario-blender-lighting-rendering) 的同机位对照方法，使用其 `bx_light` 工具检查灯位、亮度分布和色彩管理。下列参数为此模型实测选取，不能由参考图唯一确定。

- `Key` 位于相机右侧 44°、仰角 50°，面光源尺寸 0.77 × 0.94 米。降低 `Fill`、`Skylight` 和 `Low return` 的功率，保留下眼睑、鼻翼和下巴的投影。
- 毛发几何节点从变形后的网格采样法线，写入每根曲线的 `SurfaceNormal`。材质里的 `Follow body normals` 混合系数为 0.57，帮助眼窝和脸颊的明暗沿脸部曲面过渡。此项不改变毛发位置。
- 视口只显示部分绒毛，按 F12 查看完整效果。第 1 帧为 A 姿，第 24 帧为歪头挥手。直接打开文件或重建模型均无需额外插件。

重建命令会覆盖 `plush_portrait` 中的 Blender 文件，手工修改请先另存。第二条 Blender 命令仅重新生成单张渲染和面部 EXR。检查数据和对比排版单独生成。

```sh
blender=/Applications/Blender.app/Contents/MacOS/Blender
"$blender" --factory-startup -b --python-exit-code 1 -P scripts/light_plush_portrait.py
"$blender" --factory-startup -b --python-exit-code 1 -P scripts/light_plush_portrait.py -- --existing --review
```

## Tripo 圆脸版 · 带毛发的面部精修

[Blender 源文件](../tripo/round_apose/plush_face/round_plush.blend) · [面部对比](../tripo/round_apose/plush_face/comparison.png) · [灰模对比](../tripo/round_apose/plush_face/structure.png) · [全身对比](../tripo/round_apose/plush_face/full.png) · [正面](../tripo/round_apose/plush_face/portrait.png) · [35° 特写](../tripo/round_apose/plush_face/angle.png) · [挥手](../tripo/round_apose/plush_face/wave.png)

在分层毛发版的原网格上修改眼睑、鼻翼、口鼻和笑纹。眼球、眼窝和眼部骨骼一起移动，左右眼各外移 6.5 毫米、后移 3 毫米、下移 6 毫米。眼睑沿球面滑动，虹膜区域扩展，眼球半径保持原值。鼻尖略向前，口鼻两侧隆起，嘴角衔接脸颊。毛根继续沿用原网格三角面，唇边和上眼睑附近的毛发略微收短。

在项目根目录运行。第一条 Blender 命令读取 `plush_groom/round_plush.blend`，覆盖 `plush_face` 中的面部精修版。后两条命令渲染单张图片并检查动作中的毛发与角面间隙。灰模使用同一组灯光和同一相机，隐藏毛发并覆盖材质。对比图需另行排版。

```sh
blender=/Applications/Blender.app/Contents/MacOS/Blender
"$blender" --factory-startup -b --python-exit-code 1 -P scripts/sculpt_plush_face.py
"$blender" --factory-startup -b --python-exit-code 1 -P scripts/sculpt_plush_face.py -- --existing --review --clay
"$blender" --factory-startup -b --python-exit-code 1 -P scripts/check_plush_horns.py -- --face
```

## Tripo 圆脸版 · 分层毛发与棚拍光照

[Blender 源文件](../tripo/round_apose/plush_groom/round_plush.blend) · [参考图与前后对比](../tripo/round_apose/plush_groom/comparison.png) · [局部对比](../tripo/round_apose/plush_groom/details.png) · [正面原图](../tripo/round_apose/plush_groom/portrait.png) · [动作与视角](../tripo/round_apose/plush_groom/poses.png) · [双角与耳缘](../tripo/round_apose/plush_groom/ears.png) · [斜侧面](../tripo/round_apose/plush_groom/ear_angle.png)

保留上版的圆顶、A 姿、25 根骨骼和挥手动作。第 1 帧为正面，第 24 帧为歪头挥手。视口只显示约 4.9 万根毛，按 F12 使用 Cycles 渲染全部 828,775 根。请保留主体顶点编号，几何节点依靠原三角面定位毛根。

### 材质与光照

- 毛发分成短底绒、主体毛和稀疏长毛。额头向眉弓两侧展开，腮红区沿圆形向外梳，腹毛从胸口展开再向下收拢。角面禁止生长毛发，角根附近按与角面的实际距离修剪。
- 毛发材质 `Silk | fine fur` 根据毛根到毛尖的位置调整染色亮度。侧逆光下的透光量由 Mix Shader 控制。内耳保留细微凹凸，鼻头降低粗糙度，眼球增加透明涂层。
- `Portrait studio` 中的 `Key` 从右上方照亮脸和身体，`Rim`、`Warm edge` 勾勒耳缘。只让 `Window` 和 `Bounce` 产生镜面反光，可调整它们的位置和大小来改变眼睛高光。`Low return` 控制下巴和腹部的补光。背景对间接光线使用较暗的反射颜色，减少暖色溢出。
- 单张参考图无法确定实际灯位与曝光。对比时先保持相机不变，观察眼窝上缘、耳窝、下巴和脚下的阴影，再调整发梢亮度。

### 重新生成

在项目根目录运行。第一条 Blender 命令会从第七轮静态模型重建并覆盖 `plush_groom/round_plush.blend`，手工修改请先另存。其余命令读取已保存的文件，依次渲染单张预览、检查整段动作和可选导出无毛发 GLB。对比图需单独排版。

```sh
blender=/Applications/Blender.app/Contents/MacOS/Blender
"$blender" --factory-startup -b --python-exit-code 1 -P scripts/build_round_plush.py
"$blender" --factory-startup -b --python-exit-code 1 -P scripts/build_round_plush.py -- --existing --review
"$blender" --factory-startup -b --python-exit-code 1 -P scripts/check_plush_horns.py
"$blender" --factory-startup -b --python-exit-code 1 -P scripts/build_round_plush.py -- --existing --glb
```

## Tripo 圆脸版 · 蒙皮、骨骼与毛发

[Blender 源文件](../tripo/round_apose/rigged_plush/round_plush.blend) · [参考图与动作对比](../tripo/round_apose/rigged_plush/comparison.png) · [正面](../tripo/round_apose/rigged_plush/portrait.png) · [斜侧面](../tripo/round_apose/rigged_plush/quarter.png) · [耳尖与双角](../tripo/round_apose/rigged_plush/ears.png) · [角根特写](../tripo/round_apose/rigged_plush/ear_angle.png) · [挥手](../tripo/round_apose/rigged_plush/wave.png) · [蒙皮 GLB](../tripo/round_apose/rigged_plush/round_skin.glb)

基于第七轮高模。选中 `RoundRig`，进入姿态模式即可调整 25 根骨骼。第 1 帧为 A 姿，第 24 帧为歪头挥手。按空格播放 `Hello`，第 1–73 帧以 24 fps 循环。每个顶点最多受 4 根骨骼影响。

耳尖和外耳缘增加毛发密度，角根附近逐渐收短，双角表面禁止生长毛发。视口显示约 4.9 万根毛，按 F12 使用 Cycles 渲染全部 716,898 根。几何节点根据主体网格的三角形顶点编号更新毛发位置。重新拓扑或改变顶点顺序后需重新生成毛发。

GLB 包含减面的主体、独立眼球、顶点色、骨骼和挥手动作，共 303,274 个三角形。Blender 毛发曲线和摄影棚仅保存在源文件里。

## Tripo 圆脸静态高模 · 第七轮

[Blender 高模](../tripo/round_apose/refined_ears/round_ears.blend) · [静态 GLB](../tripo/round_apose/refined_ears/round_ears.glb) · [参考图与两版灰模](../tripo/round_apose/refined_ears/comparison.png) · [耳朵局部](../tripo/round_apose/refined_ears/details.png) · [灰阶眼睛预览](../tripo/round_apose/refined_ears/preview.png) · [全身三视图](../tripo/round_apose/refined_ears/views.png)

在第六轮高模上减薄耳背、扩大内耳凹面，抬高耳朵下缘并柔化耳根。保留独立眼球、圆顶和静态 A 姿，未绑定、蒙皮或添加毛发。

以下命令读取第六轮文件，覆盖 `refined_ears` 下的 Blender、GLB 和单张渲染图。手动雕刻的版本请先另存。

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup -b --python-exit-code 1 -P scripts/sculpt_round_ears.py -- --review
```

## Tripo 圆脸静态高模 · 第六轮

[Blender 高模](../tripo/round_apose/separate_eyes/round_eyes.blend) · [静态 GLB](../tripo/round_apose/separate_eyes/round_eyes.glb) · [参考图与眼神预览](../tripo/round_apose/separate_eyes/gaze.png) · [两版纯灰模](../tripo/round_apose/separate_eyes/comparison.png) · [眼睑细节](../tripo/round_apose/separate_eyes/details.png) · [三视图](../tripo/round_apose/separate_eyes/views.png)

从第五轮高模重建眼窝和眼睑。主体为 `RoundMonster`，`Eye.L` 和 `Eye.R` 各以球心为原点，可以单独旋转。保留圆顶和静态 A 姿，无蒙皮、骨骼、动画或毛发。

在 Blender 中切换到材质预览即可查看灰阶虹膜和瞳孔。虹膜使用顶点颜色，眼球高光来自环境反射。文件只保存三个网格对象，预览灯光和相机在渲染时生成。

以下命令读取第五轮文件，覆盖 `separate_eyes` 下的 Blender、GLB、全身灰模、面部灰模和灰阶眼睛单张预览。手动雕刻的版本请先另存。

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup -b --python-exit-code 1 -P scripts/sculpt_round_eyes.py -- --review
```

## Tripo 圆脸静态高模 · 第五轮

[Blender 高模](../tripo/round_apose/soft_transition/round_sculpt.blend) · [静态 GLB](../tripo/round_apose/soft_transition/round_sculpt.glb) · [参考图与两版灰模](../tripo/round_apose/soft_transition/comparison.png) · [局部对比](../tripo/round_apose/soft_transition/details.png) · [三视图](../tripo/round_apose/soft_transition/views.png)

从第四轮高模继续调整，补足下颌两侧的弧度，平滑脸颊下缘和颈部前方的转折。保留圆顶、眼睛、鼻尖和笑线。模型保持静态 A 姿，无骨骼、蒙皮或毛发。

以下命令读取第四轮文件，覆盖 `soft_transition` 下的 Blender、GLB 和三张全身灰模图。手动雕刻的版本请先另存。

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup -b --python-exit-code 1 -P scripts/sculpt_round_tripo.py -- --soft-transition --review
```

## Tripo 圆脸静态高模 · 第四轮

[Blender 高模](../tripo/round_apose/round_contour/round_sculpt.blend) · [静态 GLB](../tripo/round_apose/round_contour/round_sculpt.glb) · [参考图与两版灰模](../tripo/round_apose/round_contour/comparison.png) · [局部对比](../tripo/round_apose/round_contour/details.png) · [三视图](../tripo/round_apose/round_contour/views.png)

从第三轮高模继续调整。让下巴中央略向前、向下延伸，收圆耳根下方的脸颊外沿，平滑嘴角下方与下颌之间的过渡。保留第三轮的眼睛、鼻尖和笑线。模型保持圆顶和 A 姿，无骨骼、蒙皮或毛发。

以下命令读取第三轮文件，覆盖 `round_contour` 下的 Blender、GLB 和三张全身灰模图。手动雕刻的版本请先另存。

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup -b --python-exit-code 1 -P scripts/sculpt_round_tripo.py -- --round-contour --review
```

## Tripo 圆脸静态高模 · 第三轮

[Blender 高模](../tripo/round_apose/face_balance/round_sculpt.blend) · [静态 GLB](../tripo/round_apose/face_balance/round_sculpt.glb) · [参考图与两版灰模](../tripo/round_apose/face_balance/comparison.png) · [局部对比](../tripo/round_apose/face_balance/details.png) · [三视图](../tripo/round_apose/face_balance/views.png)

从第二轮高模继续调整，略微拓宽眼睛，让眼球表面向前收圆。收薄口鼻两侧，柔化与脸颊的交界，保留鼻下浅沟和上扬的笑线。圆顶、下巴和 A 姿沿用第二轮，仍为无骨骼、无蒙皮的静态网格。

以下命令读取第二轮文件，覆盖 `face_balance` 下的 Blender、GLB 和三张全身灰模图。手动雕刻的版本请先另存。

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup -b --python-exit-code 1 -P scripts/sculpt_round_tripo.py -- --balance-face --review
```

## Tripo 圆脸静态高模 · 第二轮

[新版 Blender](../tripo/round_apose/soft_face/round_sculpt.blend) · [静态 GLB](../tripo/round_apose/soft_face/round_sculpt.glb) · [参考图与两版灰模](../tripo/round_apose/soft_face/comparison.png) · [局部对比](../tripo/round_apose/soft_face/details.png) · [三视图](../tripo/round_apose/soft_face/views.png)

从下方第一轮的 Blender 高模继续调整。减浅眼窝和嘴角的凹陷，保留眼睑边缘及微笑弧线，收圆下巴两侧。模型为单一封闭网格，保持 A 姿，无骨骼、蒙皮和动画。

以下命令读取第一轮文件，重新生成 `soft_face` 下的 Blender、GLB 和三张全身灰模图。若有手动雕刻，请先另存。

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup -b --python-exit-code 1 -P scripts/sculpt_round_tripo.py -- --soften-face --review
```

## Tripo 圆脸静态高模 · 第一轮

[Blender 高模](../tripo/round_apose/sculpt/round_sculpt.blend) · [静态 GLB](../tripo/round_apose/sculpt/round_sculpt.glb) · [参考图对照](../tripo/round_apose/sculpt/comparison.png) · [局部前后对比](../tripo/round_apose/sculpt/details.png) · [三视图](../tripo/round_apose/sculpt/views.png)

本版从圆脸 Tripo A 姿副本开始，去除四个眼球凸点，平滑耳根与耳缘，收圆下巴并整理颈部连接。保留单一封闭网格、圆顶和原始站姿，共 988,284 个顶点、1,976,564 个三角面。尚未蒙皮、绑定或添加毛发。原始 Tripo 高模与已绑定的旧版 Web Studio 资产保留。

从原始 A 姿副本重新生成静态高模可使用下方命令。它会覆盖修形版的 Blender、GLB 和三张全身灰模图，手动雕刻的版本请另存。

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup -b --python-exit-code 1 -P scripts/sculpt_round_tripo.py -- --review
```

## 圆脸造型对照

[参考图与两版灰模](../tripo/round_apose/comparison.png)使用相同机位和灯光对比两个模型。Web Studio 继续使用下方带动画的 Blender 版本。

- **Tripo 新生成的 A 姿**　[原始 GLB](../tripo/round_apose/tripo_round.glb) · [Blender 副本](../tripo/round_apose/tripo_round.blend) · [三视图](../tripo/round_apose/views.png) · [输入图](../tripo/round_apose/input.png)。副本只调整了朝向、位置和整体比例，并设置了灰模材质。模型为单个网格，含 1,976,564 个三角面，无贴图、骨骼或动画。眼睛高光被生成为凸点，耳根和下巴边缘有小突起。请单独打开，当前导出脚本依赖拆分的五官部件。
- **Blender 圆顶高模**　沿下颌高度分别调整脸颊宽度与下巴厚度，平滑耳根下方到颈部的连接。查看[调整前后](../renders/sculpt/jaw/comparison.png)、[侧面灰模](../renders/sculpt/jaw/profiles.png)、[毛绒版](../renders/sculpt/jaw/rendered.png)和[上版高模备份](versions/before_jaw/fluffy_monster_sculpt.blend)。

## 前一轮五官调整

上一版在 Blender 圆顶高模上内收了双眼和眼窝，保留原来的眼球半径。口鼻两侧与脸颊共用身体网格，鼻子、眉毛、人中和微笑线仍可独立编辑。导出时眉毛与嘴线会跟随脸部表情变形。

查看[参考图和正面灰模](../renders/sculpt/face/comparison.png)、[斜侧面和侧面灰模](../renders/sculpt/face/profiles.png)、[毛绒前后对照](../renders/sculpt/face/rendered.png)或[修改前的圆顶高模](versions/before_face/fluffy_monster_sculpt.blend)。正面灰模使用未绑定的 Blender 高模。眼距数值按 Web Studio 的 1024 像素站姿图中可见眼眶的水平中心估算。

上一版重建身体网格时去掉了头顶尖束。两角之间是圆弧，Web Studio 使用与额头相同的短绒。可查看[头顶修改前后对比](../renders/sculpt/crown_comparison.png)和[保留发束的上一版高模](versions/with_tuft/fluffy_monster_sculpt.blend)。

## 修改造型

直接打开 `fluffy_monster_sculpt.blend`。这是从 `../tripo/monster_apose_hero.glb` 重塑的无骨骼高模，使用 A 姿，正面朝 Blender 的 −Y，Z 轴向上。保留了 26 个独立部件。身体、耳窝用顶点色，眼睛贴图已打包。用材质预览看配色，用实体模式看轮廓。毛发在 Web Studio 实时生成。

手工调整后，保存文件，在项目根目录运行下方命令。它会重导出同目录的静态 GLB 和 `web-studio/assets/fluffy_monster_refined.glb`，保留手改的高模。

```sh
/Applications/Blender.app/Contents/MacOS/Blender -b --python-exit-code 1 -P scripts/refine_tripo.py -- --from-blend --rig
```

导出器按名字查找部件，使用当前模型的原点、比例和朝向。移动眼球或嘴部时，需要同步修改 `scripts/refine_tripo.py` 中的 `EYE_X/Y/Z` 和 `web_lod` 里的嘴部骨骼位置，以及 `groom.js` 和 `furShader.js` 中的面部坐标。加上 `--review` 可从当前高模更新三视图和配色预览。实时眼球、眼睑和表情口型由这些位置生成。大幅调整头身比例后也需更新毛流和骨骼分区。未绑定的高模采用体素重建网格，尚未做手工动画拓扑。

## 从 Tripo 原件重新生成

下面的命令会覆盖新版高模、导出物和分角度预览，包括手工雕刻的内容。保留手工修改时请用上方命令。Tripo 原件和 v9 模型保留。

```sh
/Applications/Blender.app/Contents/MacOS/Blender -b --python-exit-code 1 -P scripts/refine_tripo.py -- --review --rig
```

## 实时预览

```sh
python3 -m http.server 8327 --bind 127.0.0.1 --directory web-studio
```

打开 [互动预览](http://127.0.0.1:8327/) 或 [四个动作对照](http://127.0.0.1:8327/compare.html)。当前版本保留了原工程的 11 个动画片段，Android 使用的旧版资产未更改。
