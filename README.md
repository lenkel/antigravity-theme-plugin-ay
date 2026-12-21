# Antigravity Dual Theme Plugin: 夏夜微光 & 晴空溪畔

<p align="center">
  <img src="assets/logo.svg" width="84" alt="Firefly Night & Clear Stream Logo" />
</p>

一款面向 **Google Antigravity** 的双模式自定义护眼主题插件，包含 **一暗一亮** 两套完整主题、高清混合壁纸（WebP Base64 内嵌 + 低开销纯 SVG/CSS 动效，零 `feGaussianBlur` 滤镜）以及全项通过 WCAG AA 校验的 UI 与 Prism 语法高亮配色。

---

## 内置主题一览

### 1. 夏夜微光 · Firefly Night（深色 `dark`）
- **护眼配色**：深午夜墨青底色（`#0B1215` → `#111C21`）、柔和浅灰白正文（`#E2E8F0`，对比度 `15.32:1`）、暖琥珀黄主强调色（`#F6D365`）与柔和微光青（`#9EF0B8`）。
- **Home 混合壁纸**（`assets/home-firefly-night.svg`）：月夜远林与微光湖面高清插画 + **30 只三层景深异步呼吸、曲线漂移的纯 SVG 萤火虫**。
- **Chat 双层壁纸**（`assets/chat-bg.svg` + `assets/chat-column-fireflies.svg`）：极暗墨青远林底图 + 底部输入框呼吸微光与 **14 只轻盈升腾的萤火虫**，保障核心阅读与代码块干净易读。

<p align="center">
  <img src="source/home-bg-raw.jpg" width="48%" alt="夏夜微光 Home 底图" />
  <img src="source/home-bg-raw-v1-dark.jpg" width="48%" alt="夏夜微光 Chat 极暗底图" />
</p>

### 2. 晴空溪畔 · Clear Stream（亮色 `light` · 新海诚盛夏画风）
- **护眼配色**：晴空微青云白底色（`#F3F8FB`）、磨砂云白卡片（`#FFFFFFDE`）、深松石墨字（`#132630`，对比度 `14.57:1`）、晴空钴蓝主按钮（`#156EB8`）与清溪翡翠青（`#0B756A` / `#0E7490`）。
- **Home 混合壁纸**（`assets/home-clear-stream.svg`）：盛夏钴蓝晴空、立体白积云、苍翠青山与清澈溪水高清插画 + **5 条清风丝线 + 10 片青翠飘飞小树叶 + 10 枚细羽蒲公英白绒 + 10 处溪面星芒波光**。
- **Chat 双层壁纸**（`assets/chat-clear-stream-bg.svg` + `assets/chat-clear-stream-column.svg`）：原生高明度锐利新海诚淡彩宽谷留白插画（零模糊、零白雾，中心阅读区对 `#132630` 正文对比度达 **`13.05:1`**）+ 底部输入框清风丝线、微叶与蒲公英动效。

<p align="center">
  <img src="source/clear-stream-raw.jpg" width="48%" alt="晴空溪畔 Home 底图" />
  <img src="source/clear-stream-chat-raw.jpg" width="48%" alt="晴空溪畔 Chat 原生清淡留白底图" />
</p>

---

## 目录结构

```text
.
├── plugin.json                         # Antigravity 插件清单
├── themes/
│   ├── firefly-night.json              # 暗色主题：夏夜微光 · Firefly Night
│   └── clear-stream.json               # 亮色主题：晴空溪畔 · Clear Stream
├── assets/
│   ├── home-firefly-night.svg          # 暗色 Home 混合壁纸（<= 512 KiB）
│   ├── chat-bg.svg                     # 暗色 Chat 底图
│   ├── chat-column-fireflies.svg       # 暗色 Chat 输入框环绕萤火虫层
│   ├── home-clear-stream.svg           # 亮色 Home 混合壁纸（<= 512 KiB）
│   ├── chat-clear-stream-bg.svg        # 亮色 Chat 原生淡彩底图
│   ├── chat-clear-stream-column.svg    # 亮色 Chat 夏日微风动效层
│   └── logo.svg                        # 插件图标
├── source/                             # 原始高清底图（用于二次调色与重新构建）
│   ├── home-bg-raw.jpg
│   ├── home-bg-raw-v1-dark.jpg
│   ├── clear-stream-raw.jpg
│   └── clear-stream-chat-raw.jpg
└── scripts/
    └── build_and_install.py            # 一键 WebP 压缩、SVG 合成、XML/WCAG 校验与全局安装脚本
```

---

## 安装与使用

### 方式一：一键脚本构建并安装（推荐，支持二次微调）

需要 Python 3.10+ 与 Pillow（`pip install pillow`）：

```bash
git clone https://github.com/lenkel/antigravity-theme-plugin-ay.git
cd antigravity-theme-plugin-ay
python scripts/build_and_install.py
```

脚本会自动完成 WebP 压缩、SVG 合成、XML/体积/WCAG 对比度校验，并将干净插件包同步到 `~/.gemini/config/plugins/firefly-night/`。

### 方式二：手动复制安装（无需 Python）

直接将本仓库中的 `plugin.json`、`themes/`、`assets/` 复制到 Antigravity 全局插件目录：
- **Windows**: `%USERPROFILE%\.gemini\config\plugins\firefly-night\`
- **macOS / Linux**: `~/.gemini/config/plugins/firefly-night/`

### 启用主题

1. 在 Antigravity 中打开 **Settings > Appearance > Preset**（或在 **Plugins / Customizations** 中打开 `firefly-night` 插件卡片）；
2. 深色模式下选择 **夏夜微光 · Firefly Night**，浅色模式下选择 **晴空溪畔 · Clear Stream** 即可生效。

---

## 性能与无障碍设计

- **低开销动画**：所有光晕与动效均使用纯 SVG `<radialGradient>` 与 CSS `@keyframes`，严禁使用高开销的 `feGaussianBlur` 滤镜。
- **无障碍兼容**：所有动态壁纸均内置 `@media (prefers-reduced-motion: reduce)` 静态回退。
- **对比度保障**：两款主题全部核心 UI Token 与 Prism 语法高亮均通过 WCAG AA 自动化校验，亮色 Chat 中心阅读区实测达到 WCAG AAA（`13.05:1`）。

---

## License

本项目采用 **[CC BY-NC-SA 4.0](./LICENSE)**（知识共享 · 署名-非商业性使用-相同方式共享 4.0 国际许可协议）：

- **BY（署名）**：使用、分享或修改本项目时，需保留原作者署名与协议链接。
- **NC（非商业性使用）**：禁止将本项目或基于本项目修改后的衍生版本用于任何商业用途或售卖。
- **SA（相同方式共享）**：基于本项目进行的任何修改与二次分发，必须同样采用 **CC BY-NC-SA 4.0** 协议免费公开共享。
