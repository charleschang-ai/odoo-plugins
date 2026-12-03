# 市场说明页生成工具

这个文件夹不是 Odoo 模块（没有 `__manifest__.py`），市场扫描仓库时会跳过它。它生成各模块 `static/description/` 下的文件：

| 文件 | 由谁生成 |
|---|---|
| `icon.png`（200×200） | `python store_pages/art.py icons` |
| `assets/screenshots/*.png` | `node store_pages/shoot.mjs store_pages/shots/<场景>.mjs` |
| `banner.png`（1120×560） | `python store_pages/art.py banners`（用截图拼成，先截图） |
| `index.html` | `python store_pages/build.py` |

- 说明页的英文文案都在 `pages.py`，改完重新运行 `build.py` 即可；图标颜色和图形在 `art.py` 的 `MODULES`。
- 市场规则：说明页只能用英文，不能有 JS，外链只能是 `static/description` 里的文件、YouTube 和 mailto。
- 截图需要 Node 22+ 和 Chrome，并且要有一个跑着的 Odoo 20 演示库（默认 `http://127.0.0.1:8079`，可用环境变量 `ODOO_URL`、`ODOO_LOGIN`、`ODOO_PASSWORD` 改）。
- 场景文件：`ui.mjs`（表头冻结、讨论区）、`attach.mjs`（Word 预览、在线表格、带图导出结果）、`smart.mjs`（智能导入）、`paste.mjs`（从 Excel 粘贴）、`export.mjs`（导出对话框和导出文件）。
- 只重拍某几张：`node store_pages/shoot.mjs store_pages/shots/smart.mjs si_sale_01_preview,si_sale_02_order`。
- 有些截图依赖演示库里的数据（38 行的报价单 S00023、带附件的报价单 S00024、先用智能导入建好的 DEMO- 产品），换一个库要先准备这些数据。
