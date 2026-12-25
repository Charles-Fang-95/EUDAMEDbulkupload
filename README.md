# EUDAMED Bulk Upload 助手 / EUDAMED Bulk Upload Helper

> 当前版本 **1.0.10 · 公开测试版**，对应 EUDAMED Production XSD **3.0.36.2**。
> Current version **1.0.10 · Public Beta**, built for EUDAMED Production XSD **3.0.36.2**.

---

# 中文

## 简介

这是一个**本地运行的网页小工具**，帮医疗器械企业把 EUDAMED 的设备数据从 Excel 转成可上传的官方 XML：

> 下载 Excel 模板 → 填写 → 导入本地工具 → 自动校验 / 管理 → 按官方 service 生成 bulk upload XML → 上传到 EUDAMED。

- 支持 **MDR / IVDR**（Regulation Device）和 **MDD / AIMDD / IVDD**（Legacy Device / EUDI）。
- 支持 7 类官方 UDI/Devices 上传和更新 service：`DEVICE.POST`、`UDI_DI.POST`、`Basic_UDI.PATCH`、`UDI_DI.PATCH`、`MARKET_INFO.PUT`、`PACKAGE_UDI.PUT`、`PRODUCT_DESIGNER.PUT`。
- 自动处理官方 **300 条/XML** 上限：超出时自动拆成多个 XML，并打包成 ZIP 附带上传顺序清单（manifest）。
- 数据只存在你自己的电脑上（本地 SQLite）。

> ⚠️ 这是**个人开发的非官方工具**，与欧盟委员会 / EUDAMED 官方无任何关联。它不替你判断合规，最终一切以 EUDAMED 官方平台为准。

## 适用对象

面向企业**法规事务（RA）人员**，不需要懂编程也能用。界面支持**中英双语**，右上角一键切换。

## 如何下载

v2.18 增加 155 声明、UDI 物质归属和专用更新字段，保留 CW019。v2.15、v2.16 和 v2.17 可直接导入。请用新版工具重新导出未上传的旧 XML。2026-12-25 核对时，[Production](https://webgate.ec.europa.eu/eudamed-help/en/documentation/technical-documentation.html) 已升至 XSD 3.0.36.2，[Playground](https://webgate.ec.europa.eu/eudamed-play-help/en/documentation/technical-documentation.html) 仍使用 3.0.36.1 且没有 CW019。请核对测试环境版本后使用匹配的 XML 验收。

### 方式 A：下载现成包（推荐，非技术用户）

到 GitHub Releases 页面下载对应系统的最新 ZIP；如果 GitHub 访问慢或失败，可使用 Gitee 国内镜像：

- GitHub 最新版本：<https://github.com/Charles-Fang-95/EUDAMEDbulkupload/releases/latest>
- Windows 最新包：<https://github.com/Charles-Fang-95/EUDAMEDbulkupload/releases/latest/download/EUDAMED_Local_Beta_Windows.zip>
- Apple 芯片 Mac 最新包：<https://github.com/Charles-Fang-95/EUDAMEDbulkupload/releases/latest/download/EUDAMED_Local_Beta_Mac_arm64.zip>
- Gitee 国内镜像：<https://gitee.com/Charles-Fang-95/EUDAMEDbulkupload/releases>

Windows 用户建议按这个顺序操作：

1. 打开上面的 Releases 页面。
2. 在 `Assets` 中下载 `EUDAMED_Local_Beta_Windows.zip`。
3. 右键 ZIP → 全部解压 / Extract All，不要直接在压缩包里运行。
4. 进入解压后的文件夹，双击启动程序。
5. 浏览器会打开本地地址 `http://127.0.0.1:8765`；如果没有自动打开，请手动复制这个地址到浏览器。

Apple 芯片 Mac 用户：

1. 在 `Assets` 中下载 `EUDAMED_Local_Beta_Mac_arm64.zip`。
2. 解压后打开 `EUDAMED Local Beta.app`；需要 macOS 13 或更高版本，并预先安装 Python 3.10 或更高版本。
3. 当前 Mac 包使用本地签名、未经 Apple 公证。首次启动如被 Gatekeeper 拦截，请按住 Control 点击应用，选择“打开”并确认。
4. Mac 用户数据保存在 `~/Library/Application Support/EUDAMED Local Beta/local_beta_data`，替换应用不会删除该目录。

> 注：需要作者先发布 Release，上面的下载链接才会有内容。如果页面是空的，说明还没发布正式包，请先用方式 B，或联系作者。

### 方式 B：从源码运行（开发者 / 暂无现成包时）

需要本机有 **Python 3**（建议 3.10 以上）。常用的 Excel 依赖（openpyxl 等）已随仓库内置在 `EUDAMED_TOOL_v2/lib/`，一般无需额外安装。

```bash
git clone https://github.com/Charles-Fang-95/EUDAMEDbulkupload.git
cd EUDAMEDbulkupload
python3 run_local_beta.py
```

然后用浏览器打开：

```text
http://127.0.0.1:8765
```

## 如何更新

1. 在工具的「帮助」页点 **检查更新**——它会优先读取 GitHub Releases；如果 GitHub API 访问失败，会尝试读取 Gitee 镜像 Release。
2. Windows 用户先退出旧工具，将新版 ZIP 完整解压到一个新目录。首次启动前，把旧 `.exe` 旁的整个 `local_beta_data` 文件夹复制到新 `.exe` 旁边。保留旧目录，打开新版后在产品库核对产品数量。
3. Mac 用户退出旧工具，在同一用户账户下替换 `.app` 即可继续使用原库。两个平台如已设置 `EUDAMED_DATA_DIR`，请让新版继续指向原数据目录。

> 工具版本和官方 XSD 版本是**绑定**的：EUDAMED 升级 XSD 时必须整包更新工具，不能只替换 XSD 文件，否则生成的 XML 会不合规。

## 工具怎么用

1. **下载模板**：顶栏「下载模板」，或直接用仓库里的中文模板 `EUDAMED_Template_v2.18.xlsx`；海外用户可使用英文模板 `EUDAMED_Template_v2.18_EN.xlsx`。
2. **填写 Excel**：在 Excel / WPS 里填数据（填写规则见下一节）。
3. **导入 Excel**：在「导入 Excel」页上传，系统立即校验并显示新增 / 已更新 / 未变化 / 错误行。产品库会保留历史记录；导入完成后可直接点击“查看本次导入”或“导出本次导入”。
4. **产品库**：浏览、搜索、按导入批次或 Manufacturer SRN 筛选；列表分页显示当前范围与总匹配数量，详情页可做临时修正（正式维护建议回到 Excel）。
5. **导出任务**：选择 service → 筛选记录 → 先「预检」→ 再「生成 XML」。“导出全部筛选结果”不受当前页显示数量限制；超过 300 条会自动拆分成多个 XML 并打成 ZIP，manifest 会标明**上传顺序**。
6. **上传 EUDAMED**：按页面 / manifest 指引上传。**先在 Playground TEST 环境验收**，通过后再上生产。

辅助功能：
- **迁移模板**（`/migrate-template`）：把旧版或客户自有的 EUDAMED Excel 搬到当前 v2.18 模板，并生成迁移报告；能确指的字段才自动搬，搬不准的列会列在报告里。
- **XSD 版本**页：核对工具内置 XSD、本地 XSD 包、官方文档页版本是否一致。

### 从旧版升级与更新登记

1. 退出旧程序，完整复制数据目录。新工具首次升级旧库时会先备份数据库。保留原件和新版产生的记录，回退时用旧程序打开独立的旧备份。
2. 重复 Basic 出现身份、等级或子表关联冲突时先改原表。可选择的共用值由导入页列出，确认前整批不写。明确独立的正常组可与错误组分开处理。相同代码跨法规或发码机构并存受本地库限制，请分库处理。
3. MDR 器械及 MDD/AIMDD 分别核实 155（人血或血浆衍生药物）和 158（药物）。旧表缺 155 时，在 Basic 详情补填，或在 `/declarations` 逐项选中符合条件的记录并注明确认依据。AIMDD、III 类等高风险情形逐条核对。按 UDI 指定物质，历史 Basic 明细只读。带 CAS 或 EC 的 CMR、内分泌干扰物限一个名称，XML 省略语言。无编号或药物类名称须提供具体语言，药物类不得填 CAS/EC。
4. PATCH 前，在对应详情页核对平台当前正整数版本和登记字段，填写依据。版本改变后重新核对。普通 UDI 更新不发送市场、包装或原始制造商。更正首投国时选择 `Correct First Market` 并在 `Registered Market Countries` 用空格列出已登记国家，国家集合保持一致。
5. 市场、包装 PUT 各填对应集合的当前版本。仅首次新建填 0，提交版本为当前值加一。已有包装在 `Registered Package Quantities` 填现有代码和数量，如 `P1=5 P2=10`。原始制造商仅在初始登记为手工组织时可更新，填写 `ORGANISATION` 和组织当前正整数版本。请按登记资料手工核对，工具不会联网读取登记值。
6. Legacy 不可追加 UDI 或单独更新包装。历史不适用字段请纠正，或在 UDI 详情确认从 XML 排除。Legacy 和 UDI 更新均不能选择 `Not intended for the EU market`。详情与待验证项见[验证记录](docs/V1.0.10_VALIDATION.md)。

### 导入冲突与登记核对

- 已有记录的明细行有错时，先检查导入报告中的文件、工作表和行号。改正后重导，打开 Basic 详情，核对已保存的共用字段、关联 UDI 和明细，再填写核对人、依据与处理结果并重输 Basic 编码。只重导一行不会解除原冲突。
- 已登记 Basic 在追加 UDI 或更新 UDI 前须核实登记基线。若上次核对录错版本或固定字段，先对照平台修正并保存本地记录，再在详情页展开「更正误录的本地登记基线」。比较新旧值，填写原因和依据并二次确认。正常升版用普通核实，纠错不改变平台登记值。
- 更正首投国仅适用于在售的 UDI 更新。希腊填 GR 或 EL 均按 EL 核对。停止投放时请取消更正，保留市场明细。工具会在本次 XML 省略市场节点。
- 同一 UDI 的 CW999 和 SHC099 分别按语言检查。每类每种语言只填一条说明，英文 en 与 EN 算同一语言。

## 模板怎么用

模板 `EUDAMED_Template_v2.18.xlsx` / `EUDAMED_Template_v2.18_EN.xlsx` 的字段结构完全一致：

- **四个法规主录入表**：`MDR`、`MDD_AIMDD`、`IVDR`、`IVDD`。Legacy 专属字段仅出现在 `MDD_AIMDD` / `IVDD`；独立 PR/SPP 仅在 `MDR` 使用。本身作为器械注册的 System / Procedure Pack 在 MDR、MDD、AIMDD 下选择 Device。
  - 第 1 行 = 字段名，第 2 行 = 填写说明（中文模板为中文，英文模板为英文），第 3 行 = 示例（前三行已锁定，请勿改）。
  - **正式数据从第 4 行开始填**。
- **9 个明细表**：`Trade Names`、`Market Info`、`Package Info`、`Device Certificates`、`Clinical Sizes`、`Annex XVI Purposes`、`Critical Warnings`、`Storage Conditions`、`CMR Substances`，通过 `UDI-DI Code` / `Basic UDI-DI Code` 与主表关联。
- 下拉选项（语言、国家、签发机构、储存 / 警告类型等）直接来自官方 XSD，会随 XSD 升级自动更新。

**关键填写规则：**
- 编码类字段（UDI / GTIN、Basic UDI-DI、Package UDI-DI、Reference、SRN、EMDN）必须按**文本**维护，避免 Excel / WPS 把它变成科学计数法或丢掉前导 0。
- `Basic - Special Device Type` 不是自由文本，必须使用法规 sheet 内的官方枚举下拉；普通器械留空。
- `CMR Substances / Substance Type` 不是自由文本，必须从当前工具支持的 5 类下拉中选择。
- `CMR Substances` 中 CAS/EC 仅对 CMR 1A/1B 和 Endocrine Disrupting 类型输出；Medicinal Product / Human Blood or Plasma 类型填入 CAS/EC 会阻止导出。
- `Basic - Is Suture/Staple/Filling/Brace (IIb Implant)` 仅 Class IIb + Implantable 时适用，必须使用 `TRUE/FALSE`。
- MDD/AIMDD/IVDD 每行先选择 `Legacy - Has Assigned UDI-DI?`。已有 UDI-DI 时，XML 自动派生 EUDAMED DI `B-<UDI-DI>` / `EUDAMED`，UDI-DI 层仍保留原始代码和真实发码机构。
- 没有 UDI-DI 时，由制造商在 `Legacy - EUDAMED DI Input` 提供 1–21 个字符的唯一主体；工具不决定主体、不改变大小写，只按官方字符值、质数权重、模 1021 和校验字符表生成配对的 `B-` EUDAMED DI 与 `D-` EUDAMED ID。
- 旧记录已有 `B-` / `D-` 时，可不填主体和 `Local - Record ID`，但必须同时提供合法且后缀一致的标识对；关联 sheet 可直接填写正式 B-/D- 编码。首次生成 B-/D- 时仍须填写唯一的 `Local - Record ID`。
- 导入成功后可下载 `NORMALIZED_EUDAMED_Template_v2.18_<timestamp>.xlsx`。副本填入最终标识与关联，不覆盖用户上传的原始 Excel。
- 本地只能检查格式、校验字符和当前工作簿和本地库中的冲突；最终标识唯一性仍需在 EUDAMED Playground/Production 确认。生成 XML 前请复核，正式提交前必须先在 Playground 验证。本工具不是欧盟委员会官方产品。
- IVDR/IVDD 也需要确认 `Basic - Presence of Human Tissues` 和 `Basic - Presence of Animal Tissues`；`Containing Latex` 和 `Reprocessed Single Use Device` 不适用于 IVDR/IVDD。
- `UDI - New Device (IVDR)` 仅 IVDR Regulation Device 输出；IVDD legacy 不输出该字段。
- `Market Info`：同一个 UDI-DI 可以填多个上市国家，但 `Originally Placed on Market`（首个投放成员国）**必须且只能有一个 `TRUE`**，其余填 `FALSE`。
- 多语言 / 多个商品名请用 `Trade Names` 明细表；主表的 Trade Name 只是快捷输入。若同一商品名不限定具体语言，`Language` 请选择 `ANY`，不需要为 27 种语言重复建 27 行；v2.9 模板中高频一对多明细表已扩展到第 10000 行，主表保持第 3000 行以减少卡顿。
- UDI-PI 类型字段（Lot/Batch、Expiration Date 等）仅用于 MDR/IVDR Regulation Device 或 SPP 的 productionIdentifier 声明；MDD/AIMDD/IVDD Legacy 不要求填写，也不会输出到 XML。
- 触发 MDR Art. 29(3) / IVDR Art. 26(2) 或 legacy 指令证书场景时，请在 `Device Certificates` 明细表填写 product certificate 信息；工具会输出 `deviceCertificateLinks`，但 NB 确认仍发生在 EUDAMED 官方流程中。
- MDR 产品如需要提交结构化临床尺寸，请使用 `Clinical Sizes` 明细表；IVDR / legacy 器械填了会被预检提示并在导出时忽略。
- MDR Annex XVI 非医疗目的产品请使用 `Annex XVI Purposes` 明细表选择具体 Non-Medical Device Type；旧版 TRUE/FALSE 布尔值无法自动推断具体类型。

## 注意事项

- **非官方软件**，与欧盟委员会 / EUDAMED 无关联；按「现状」提供，不保证生成的 XML 一定符合 EUDAMED 要求；**数据准确性与合规责任由使用者承担**。正式提交前请务必在 EUDAMED Playground（测试环境）验收：<https://webgate.training.ec.europa.eu/eudamed-play/landing-page#/>
- **DTX 规则（重要）**：一次 `DEVICE.POST` 里，每个 Basic UDI-DI 只能创建一次（随它的第 1 个 UDI-DI 一起）；允许追加时，同一个 Basic 下的其余 UDI-DI 必须走 `UDI_DI.POST` 追加。可先预检，再勾选同时生成后续 UDI_DI.POST 文件；若重复在 DEVICE.POST 里带同一个 Basic，EUDAMED 会报「already exists」。
- `UDI - Additional Information URL / eIFU webpage` 对应官方 `FLD-UDID-174 - URL for additional information`，会作为 DTX XML 的 `udidi:website` 上传；这不是独立 eIFU 字段。部分字段仍**只收集、暂不输出到 XML**（如 Public Email 等）。字段核对进度见 [`docs/DATA_DICTIONARY_FIELD_AUDIT.md`](docs/DATA_DICTIONARY_FIELD_AUDIT.md)。
- 数据默认只保存在本机 `local_beta_data/`；工具**没有登录权限控制**，请勿在共享电脑上保存敏感数据。

## 版本历史

当前 **1.0.10 公开测试版 / XSD 3.0.36.2**。完整变更记录见 [`CHANGELOG.md`](CHANGELOG.md)。

## 作者与授权

- 作者：**Xiongfei Fang** · 邮箱：<qecslan@hotmail.com>
- 如果这个工具帮到你，欢迎在「帮助」页通过支付宝 / 微信 / Ko-fi 请作者喝杯咖啡。
- **版权所有 © 2026 Xiongfei Fang，保留所有权利。本软件非开源**：未经作者书面许可，不得复制、修改、分发或用于商业用途。
- 免责声明：本工具按「现状」提供，作者不对因使用或无法使用本工具造成的任何直接或间接损失负责。

> 维护者 / 目录结构 / 发布流程等内部文档见 [`docs/PROJECT_STRUCTURE.md`](docs/PROJECT_STRUCTURE.md) 与 [`docs/GITHUB_RELEASE_PROCESS.md`](docs/GITHUB_RELEASE_PROCESS.md)。

---

# English

## Introduction

This is a **local web tool** that helps medical device companies turn EUDAMED device data from Excel into upload-ready official XML:

> Download the Excel template → fill it in → import into the tool → automatic validation / management → generate bulk-upload XML per official service → upload to EUDAMED.

- Supports **MDR / IVDR** (Regulation Device) and **MDD / AIMDD / IVDD** (Legacy Device / EUDI).
- Supports all 7 current UDI/Devices upload and update services: `DEVICE.POST`, `UDI_DI.POST`, `Basic_UDI.PATCH`, `UDI_DI.PATCH`, `MARKET_INFO.PUT`, `PACKAGE_UDI.PUT`, and `PRODUCT_DESIGNER.PUT`.
- Handles the official **300-entities-per-XML** limit automatically: oversized jobs are split into multiple XML files and packed into a ZIP with an upload-order manifest.
- Data stays only on your own computer (local SQLite).

> ⚠️ This is an **unofficial, individually developed tool** with no affiliation to the European Commission or EUDAMED. It does not make compliance decisions for you — the official EUDAMED platform is always authoritative.

## Who it's for

Built for company **Regulatory Affairs (RA)** staff — no programming needed. The UI is **bilingual (中文 / English)**, switchable from the top-right corner.

## Download

### Option A: Download a ready package (recommended for non-technical users)

Download the latest ZIP for your operating system from GitHub Releases. If GitHub is slow or unavailable, use the Gitee mirror:

- GitHub latest release: <https://github.com/Charles-Fang-95/EUDAMEDbulkupload/releases/latest>
- Latest Windows package: <https://github.com/Charles-Fang-95/EUDAMEDbulkupload/releases/latest/download/EUDAMED_Local_Beta_Windows.zip>
- Latest Apple Silicon Mac package: <https://github.com/Charles-Fang-95/EUDAMEDbulkupload/releases/latest/download/EUDAMED_Local_Beta_Mac_arm64.zip>
- Gitee mirror: <https://gitee.com/Charles-Fang-95/EUDAMEDbulkupload/releases>

Recommended Windows steps:

1. Open the Releases page above.
2. Under `Assets`, download `EUDAMED_Local_Beta_Windows.zip`.
3. Right-click the ZIP and choose Extract All; do not run it from inside the compressed folder.
4. Open the extracted folder and double-click the launcher.
5. The browser should open `http://127.0.0.1:8765`; if it does not, copy this address into your browser manually.

Apple Silicon Mac steps:

1. Under `Assets`, download `EUDAMED_Local_Beta_Mac_arm64.zip`.
2. Extract it and open `EUDAMED Local Beta.app`. macOS 13+ and Python 3.10+ are required.
3. The current Mac package is ad-hoc signed and not Apple-notarized. If Gatekeeper blocks the first launch, Control-click the app, choose **Open**, and confirm.
4. Mac user data is stored under `~/Library/Application Support/EUDAMED Local Beta/local_beta_data`; replacing the app does not remove it.

> Note: the author must publish a Release first for these links to contain anything. If the page is empty, no official package has been published yet — use Option B or contact the author.

### Option B: Run from source (developers / when no package exists yet)

Requires **Python 3** (3.10+ recommended). Common Excel dependencies (openpyxl, etc.) are vendored under `EUDAMED_TOOL_v2/lib/`, so usually no extra install is needed.

```bash
git clone https://github.com/Charles-Fang-95/EUDAMEDbulkupload.git
cd EUDAMEDbulkupload
python3 run_local_beta.py
```

Then open in a browser:

```text
http://127.0.0.1:8765
```

## Update

1. On the tool's **Help** page, click **Check for updates** — it reads GitHub Releases first; if the GitHub API is unavailable, it tries the Gitee mirror release.
2. On Windows, quit the old tool and extract the entire new ZIP into a fresh folder. Before the first launch, copy the whole `local_beta_data` folder from beside the old `.exe` to beside the new one. Keep the old folder and check the product count in the new library.
3. On Mac, quit the old app and replace the `.app` under the same user account to reuse the library. On either platform, if you set `EUDAMED_DATA_DIR`, keep it pointed at your existing data folder.

> Template v2.18 adds field 155, substance ownership and dedicated service inputs. It retains CW019 and accepts v2.15 through v2.17. Regenerate pending XML files with the new tool. On 2026-12-25, [Production](https://webgate.ec.europa.eu/eudamed-help/en/documentation/technical-documentation.html) required XSD 3.0.36.2, while [Playground](https://webgate.ec.europa.eu/eudamed-play-help/en/documentation/technical-documentation.html) still used 3.0.36.1 without CW019. Check the test environment version before testing. Upgrade the complete tool package when the XSD changes.

### Import conflicts and registered values

- For an existing Basic, invalid detail rows leave the saved group intact. Check the affected rows, reimport any corrections and review all linked UDIs on the Basic page. Retype the Basic code and record the reviewer, evidence and decision to clear the conflict.
- Verify a registered Basic before adding or updating a UDI. For an incorrectly recorded baseline, save the corrected local values first. Use the separate correction form to compare the values, provide evidence and confirm twice. Use ordinary verification for a new version. Review AIMDD field 155 individually.
- Correct the first market only while on the market. GR and EL both map to EL. When ending placement, clear the correction flag. Market rows remain local and are omitted from the XML. Each UDI allows one entry per language for CW999 and one for SHC099.

## Using the tool

1. **Download the template**: top-bar "Download Template", or use `EUDAMED_Template_v2.18_EN.xlsx` from the repo. The Chinese template remains available as `EUDAMED_Template_v2.18.xlsx`.
2. **Fill in the Excel** (rules in the next section).
3. **Import Excel**: upload on the "Import Excel" page; it validates immediately and shows created / updated / error rows.
4. **Product Library**: browse, search, switch actor by Manufacturer SRN; the detail page allows quick fixes (for real maintenance, go back to Excel).
5. **Export**: choose a service → load and tick records → run "Pre-check" → then "Generate XML". Jobs over 300 entities are split into multiple XML files and packed into a ZIP whose manifest lists the **upload order**.
6. **Upload to EUDAMED** following the page / manifest. **Validate in the Playground TEST environment first**, then go to production.

Helpers:
- **Migrate template** (`/migrate-template`): move an old or customer-specific EUDAMED Excel into the current v2.18 template and produce a migration report. Only confidently mappable fields are moved; unmapped columns are listed in the report.
- **XSD version** page: check that the tool's built-in XSD, local XSD package, and the official documentation version are consistent.

### Upgrading and updating registrations

1. Close the old app and copy the entire data folder before upgrade. The app also backs up the database before upgrading the old schema. Keep both versions of your data separate.
2. Resolve conflicting identities, risk classes and ambiguous detail links in the workbook. Review proposed shared values before any records are saved. Store colliding identifiers from different issuers or legislations in separate local libraries.
3. For MDR devices and MDD/AIMDD, verify fields 155 and 158 independently. Complete missing declarations in Basic details. Use `/declarations` only for individually selected eligible records with a documented basis. Assign substances to the specific UDI. CMR and endocrine disruptors with CAS or EC accept one name without an XML language. Other names require a specific language. Blood and medicinal substances cannot carry CAS or EC.
4. Verify the current positive version and registered fields on the relevant detail page before PATCH. Repeat for each new version. Ordinary UDI updates omit markets, packages and the original manufacturer. To correct the first market, select `Correct First Market` and enter all `Registered Market Countries` separated by spaces. Keep the country set unchanged.
5. For market and package PUT, enter the current collection version. Use 0 for creation only. The tool submits the next version. List existing packages under `Registered Package Quantities`, e.g. `P1=5 P2=10`. Only initially manual original manufacturers can be updated. Supply `ORGANISATION` and the current positive organisation version. Verify these inputs against the registration manually.
6. Legacy devices cannot use UDI_DI.POST or PACKAGE_UDI.PUT. Correct or explicitly exclude unsupported historical details. Legacy devices and UDI updates cannot use `Not intended for the EU market`.

## Using the template

`EUDAMED_Template_v2.18.xlsx` and `EUDAMED_Template_v2.18_EN.xlsx` have the same field structure:

- **Four regulation-specific main sheets**: `MDR`, `MDD_AIMDD`, `IVDR`, and `IVDD`. Legacy-only fields appear only in `MDD_AIMDD` / `IVDD`; independent PR/SPP uses `MDR`. A system or procedure pack registered as a device can select Device for MDR, MDD or AIMDD.
  - Row 1 = field name, Row 2 = filling instruction (Chinese in the Chinese template, English in the English template), Row 3 = example (first three rows are locked — do not edit).
  - **Real data starts at Row 4.**
- **Nine detail sheets**: `Trade Names`, `Market Info`, `Package Info`, `Device Certificates`, `Clinical Sizes`, `Annex XVI Purposes`, `Critical Warnings`, `Storage Conditions`, `CMR Substances`, linked to the main sheets via `UDI-DI Code` / `Basic UDI-DI Code`.
- Dropdown options (languages, countries, issuing entities, storage / warning types, etc.) come straight from the official XSD and update automatically when the XSD is upgraded.

**Key rules:**
- Code fields (UDI / GTIN, Basic UDI-DI, Package UDI-DI, Reference, SRN, EMDN) must be kept as **text**, to avoid Excel / WPS turning them into scientific notation or dropping leading zeros.
- `Basic - Special Device Type` is not free text; use the official regulation-specific dropdown, or leave it blank for ordinary devices.
- `CMR Substances / Substance Type` is not free text; select one of the five currently supported substance categories.
- In `CMR Substances`, CAS/EC is output only for CMR 1A/1B and Endocrine Disrupting; CAS/EC values block export for Medicinal Product / Human Blood or Plasma.
- `Basic - Is Suture/Staple/Filling/Brace (IIb Implant)` applies only to Class IIb + implantable cases and must be `TRUE/FALSE`.
- For each MDD/AIMDD/IVDD row, first select `Legacy - Has Assigned UDI-DI?`. If a UDI-DI exists, XML derives the EUDAMED DI as `B-<UDI-DI>` / `EUDAMED`, while the UDI-DI identifier keeps the original code and issuing entity.
- Without a UDI-DI, the manufacturer supplies its unique 1–21 character body in `Legacy - EUDAMED DI Input`. The tool does not choose the body or change case; it applies the official values, prime weights, modulo 1021 and check-character table to generate the paired `B-` EUDAMED DI and `D-` EUDAMED ID.
- Existing records may omit both the input body and `Local - Record ID` when a valid, suffix-matched `B-` / `D-` pair is provided; related sheets can reference the formal B-/D- identifier directly. A unique `Local - Record ID` remains required when generating a pair for the first time.
- After import, download `NORMALIZED_EUDAMED_Template_v2.18_<timestamp>.xlsx`. It fills final identifiers and formal links without overwriting the uploaded workbook.
- Local checks cover format, check characters and conflicts within the current workbook and local library. Confirm final uniqueness in EUDAMED Playground/Production, review the XML and test it in Playground before production. This is not an official European Commission product.
- IVDR/IVDD devices must also confirm `Basic - Presence of Human Tissues` and `Basic - Presence of Animal Tissues`; `Containing Latex` and `Reprocessed Single Use Device` do not apply to IVDR/IVDD.
- `UDI - New Device (IVDR)` is output only for IVDR Regulation Devices; it is not output for IVDD legacy devices.
- `Market Info`: one UDI-DI may have several market countries, but `Originally Placed on Market` **must have exactly one `TRUE`**; the rest should be `FALSE`.
- For multiple / multilingual trade names, use the `Trade Names` sheet; the main-sheet Trade Name is only a shortcut. If the same trade name is not language-specific, choose `ANY` instead of creating 27 duplicate language rows. In v2.9, high-volume one-to-many detail sheets are extended to row 10000, while main sheets stay at row 3000 for better Excel performance.
- UDI-PI type fields (Lot/Batch, Expiration Date, etc.) are only used for productionIdentifier declarations on MDR/IVDR Regulation Devices or SPP; MDD/AIMDD/IVDD Legacy Devices do not require them and they are not exported to XML.
- For MDR Art. 29(3) / IVDR Art. 26(2) or legacy directive certificate scenarios, fill product certificate information in `Device Certificates`; the tool writes `deviceCertificateLinks`, while NB confirmation still happens in the official EUDAMED flow.
- For MDR structured clinical sizes, use `Clinical Sizes`; values entered for IVDR / legacy devices are warned and ignored at export.
- For MDR Annex XVI non-medical devices, use `Annex XVI Purposes` to select the specific Non-Medical Device Type; old TRUE/FALSE values cannot be safely mapped.

## Important notes

- **Unofficial software**, not affiliated with the European Commission / EUDAMED; provided "as is" with no warranty that the generated XML fully meets EUDAMED requirements; **the user is responsible for data accuracy and compliance**. Always validate in the EUDAMED Playground (test) before any production submission: <https://webgate.training.ec.europa.eu/eudamed-play/landing-page#/>
- **DTX rule (important)**: within one `DEVICE.POST`, each Basic UDI-DI can be created only once (together with its first UDI-DI); where supported, the remaining UDI-DIs of that Basic must be added via `UDI_DI.POST`. Pre-check the selection and explicitly include the follow-up UDI_DI.POST files to generate both services; repeating the same Basic inside one DEVICE.POST makes EUDAMED return "already exists".
- `UDI - Additional Information URL / eIFU webpage` maps to official `FLD-UDID-174 - URL for additional information` and is exported as DTX XML `udidi:website`; it is not a separate eIFU field. Some fields are still **collected but not yet written to XML** (e.g. Public Email). Mapping review progress at [`docs/DATA_DICTIONARY_FIELD_AUDIT.md`](docs/DATA_DICTIONARY_FIELD_AUDIT.md).
- Data is stored only on your machine under `local_beta_data/`; the tool has **no login / access control**, so do not keep sensitive data on a shared computer.

## Version history

Current **1.0.10 Public Beta / XSD 3.0.36.2**. Full changelog: [`CHANGELOG.md`](CHANGELOG.md).

## Author & license

- Author: **Xiongfei Fang** · Email: <qecslan@hotmail.com>
- If this tool helps you, feel free to support the author via Alipay / WeChat / Ko-fi on the Help page.
- **Copyright © 2026 Xiongfei Fang. All rights reserved. This software is NOT open source**: it may not be copied, modified, distributed or used commercially without the author's written permission.
- Disclaimer: provided "as is"; the author is not liable for any direct or indirect loss arising from the use of, or inability to use, this tool.

> Maintainer / project-structure / release docs: [`docs/PROJECT_STRUCTURE.md`](docs/PROJECT_STRUCTURE.md) and [`docs/GITHUB_RELEASE_PROCESS.md`](docs/GITHUB_RELEASE_PROCESS.md).

### macOS 与 Original manufacturer

运行 `./script/build_and_run.sh --build-only` 生成 `dist/EUDAMED Local Beta.app` 和本机架构 Mac ZIP。Mac 需要 Python 3.10+，用户数据继续保存在 `~/Library/Application Support/EUDAMED Local Beta/local_beta_data`。此构建为本地签名、未公证版本。

原始制造商首次登记可使用 SRN 或手工组织。后者必填名称、城市、邮编、国家和 Product Designer Email。仅初始手工登记者可通过 PRODUCT_DESIGNER.PUT 更新，请填写 ORGANISATION 和当前组织版本。参见[官方业务规则](https://webgate.ec.europa.eu/eudamed-help/en/files/UDI%20Devices%20-%20business%20rules.pdf) 724、725、824。

### Additional Product Description / BR-UDID-131

System / Procedure Pack 或 Kit=TRUE（含 IVDD Legacy）必须填写每条 UDI 的 Additional Description；只要填写描述，就必须明确选择 Description Language。工具不会自动填写 en、替代描述或更改 Kit 属性。导入会保存记录并显示红色错误；DEVICE.POST、UDI_DI.POST、UDI_DI.PATCH 在缺项时阻止导出。其余普通 Regulation / Legacy 器械仍可留空。

Additional Description is required for System / Procedure Pack and Kit=TRUE, including IVDD Legacy. Any supplied description requires an explicit Description Language. No language, description or Kit status is inferred. Imports retain the records with errors; DEVICE.POST, UDI_DI.POST and UDI_DI.PATCH block export until corrected. Other ordinary Regulation / Legacy devices may leave it blank.

Official rule: [RULE-00185, formerly BR-UDID-131](https://webgate.ec.europa.eu/eudamed-help/en/files/UDI%20Devices%20-%20business%20rules.pdf), page 26. Local business checks and Production XSD validation do not establish actual EUDAMED acceptance.

### Basic 注册对象类别 / Registration Entity Type

同一 Basic 的所有 UDI 共用注册类别。注册对象为器械时选 **Device**，Device Type 保留实际属性，包括 MDR 下本身作为器械注册的 System 或 Procedure Pack。独立注册的系统或组合包选 **PR/SPP**，填写生产者 PR Actor ID、Basic 医疗目的（Basic - Additional Description）和语言，器械专属字段及 Market Info 留空。组件数量不能确定类别。请与 EUDAMED 既有 Basic 核对。v2.14 仍可导入，普通器械可按明确法规兼容解析。重新导入时，空白注册类别沿用该 Basic 已保存的类别。Excel 明确填写的合法类别与产品库不同时，导入页先列出差异；确认后按 Excel 更新，取消则整批不入库。首次导入且类别不明的组合包仍需确认。

All UDIs linked to a Basic share its registration category. Match it to the existing Basic in EUDAMED. Select **Device** for an MDR system or procedure pack registered as a device and keep its actual Device Type. Select **PR/SPP** for a separately registered system or pack. Enter the producer PR Actor ID, Basic medical purpose and its language. Leave device-only fields and Market Info blank. Component count cannot establish the category. Older v2.14 workbooks remain importable. On reimport, a blank category retains the saved Basic category. If an explicit valid category differs from the library, review the listed changes before importing. Confirm to use the Excel values or cancel the entire batch. A new pack with no category still requires confirmation.
