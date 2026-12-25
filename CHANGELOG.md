# Changelog

本文件记录本地内测工具和 Excel template 的关键变更，便于对外发包、排查客户问题和回溯 EUDAMED 规则变化。

## 1.0.10 - 2026-12-25

公开测试版，配套中英文模板 v2.18，面向 Production XSD 3.0.36.2。2026-12-25 复核时，Playground XSD 仍为 3.0.36.1，未包含 CW019。请在适配版本的 Playground 验证后再用于正式申报。

- 同 Basic 共用字段、UDI 父级、发码机构和子表引用在入库前交叉核对。冲突组暂停，独立组可继续。存在需回填生成标识的混合失败批次请先拆分。确认前不写入，异常时回滚。
- 155 人血或血浆衍生药物与 158 药物声明独立核对。旧表缺失声明须补录。物质明细按 UDI 归属，旧 Basic 明细只读。带 CAS/EC 的 CMR 和内分泌类限一个名称、不输出语言。无编号请填具体语言。
- Legacy 禁用追加及独立包装更新，排除标记、使用单元、包装及不适用物质。旧数据可保留并在详情确认排除。补充法规等级、状态、布尔及互斥条件，允许仅填型号。
- PATCH 需按登记资料核对版本和不可更新字段。普通 UDI 更新不夹带包装、市场和原始制造商。更正首投国时明确选择并核实当前国家清单。市场和包装各自填写当前集合版本，首次创建填 0。包装按外至内输出。
- 手工原始制造商组织须提供城市、国家、邮编及公开邮箱。仅初始手工组织可通过专用 PUT 更新。独立 PUT 保留主记录状态。导出先暂存，再提交任务和文件。
- 新版直接接受 v2.15–v2.17。升级前备份整个数据目录。未取得 Playground 回执，特别需核对多 UDI 物质校验、市场 deviceCriterion、非 OTHER 评论省略语言和原始制造商版本。

### 复审修正

- 证书到期日须为真实日历日期。无效日期无法覆盖已有记录，旧库中的错误日期会在首报和 Basic 更新时被拦截。修正字典中原始制造商专用更新的版本节点前缀。

- F1、F9 恢复手工组织名称的 `lsn:language=ANY`（718）。同一 UDI 的 CW999 和 SHC099 各自按语言去重检查（091），重复时要求修改。带 CAS/EC 的物质名称继续省略语言。
- F2、F3 导入冲突显示来源、行号和原因。已有 Basic 的九张明细表中有无效行时保留整组原记录。重导不会自动解锁。核对后在 Basic 详情重新输入编码并登记处理依据。
- F4、F7 已标记登记的 Basic 缺少基线时，直接追加、随首报生成的追加和 UDI 更新均需先核实。误录基线可在详情页单独更正，保留原值、纠正值、原因和核对人依据。
- F5、F6 Legacy 物质和证书按唯一派生 Basic 码定位本地记录。更正首投国时，市场明细与已登记国家对希腊代码统一按 EL 比较。
- F8 AIMDD 的 155 逐条核对，禁用批量确认为否。
- F10 字段审计按字典版本、数据表与字段 ID 分类。区分证书链接与设备证书、平台管理字段及 Legacy 本地保留项，停止按相同标题推定映射。
- F11 按 BR-UDID-046，停止投放或无意投放时，在适用的 DEVICE.POST、UDI_DI.POST 和 UDI_DI.PATCH 中省略 marketInfos 并保留本地明细。停止投放的 PATCH 若同时更正首投国则拒绝导出。在售更正仍可发送市场信息。详见[回归矩阵](https://github.com/Charles-Fang-95/EUDAMEDbulkupload/blob/v1.0.10/docs/V1.0.10_VALIDATION.md)。

## 1.0.9 - 2026-12-17

- 适配 [Production 2.36.3](https://webgate.ec.europa.eu/eudamed-help/en/documentation/technical-documentation.html)，更新 69 个官方 XSD 和完整性校验。七类导出服务的消息版本统一为 `3.0.36.2`。请用新版重新生成尚未上传的旧 XML，历史文件不会自动改写。
- 中英文模板升至 v2.17。Critical Warnings 下拉框和词汇表新增 `CW019 - Type CF applied part`，导入和导出沿用官方编码。仍可导入 v2.16 和 v2.15，使用新选项请换用 v2.17。
- 截至 2026-12-17，[Playground 3.36.2](https://webgate.ec.europa.eu/eudamed-play-help/en/documentation/technical-documentation.html) 的 XSD 仍为 `3.0.36.1`，未包含 CW019。工具面向 Production 导出。请先确认测试环境的版本并使用匹配的 XML 验收，勿手改版本号或删除警告。两环境的版本和枚举数量现已分别监测。

## 1.0.8 - 2026-12-12

- **适配 EUDAMED Production 2.36.2 / XSD 3.0.36.1（公开测试版）**：
  - 修复四段版本号识别（`3.0.36.1`）与本地 XML 属性解析；声明版本与本地 schema 独立比对，本地 schema 缺失、损坏或版本不一致时阻止导出，离线状态不再显示为与官方一致。
  - 同步官方 Production XSD 3.0.36.1 的全部 69 个 XSD 并更新官方来源 manifest；原始官方 ZIP 的 SHA-256 为 `caeb5050...`，运行时 XSD 集合另行校验完整性。
  - 同步 `CountryEnum` 缩减后的 224 项国家代码，同时覆盖原始制造商 `Product Designer Country` 与 `Product Designer SRN` 国家前缀校验；`Market Info` 保持 32 项不变。旧模板/历史库含已移除国家码时保留原值并报出定位，不静默删改。
  - 补齐 `Max Number of Reuses` 999999 上限拦截（`RULE-00160` / `integer-1ToMax`）并修复数字 `0` 被误判为空的缺陷。
  - 落地 `RULE-00182` 与 `RULE-00187`（MDR Art. 52(4) WET）：修复 Class IIb 植入且非 WET 器械漏报证书提示的缺陷，区分必需提示与条件适用提示；限制非适用器械输出 `IIb_implantable_exceptions`。保留旧列键与历史 `FALSE` 不自动改写，请涉及 Class IIb 植入器械的用户按新版 WET 口径自行复核。
  - 统一 `Basic_UDI.PATCH` / `UDI_DI.PATCH` 版本号合同：保留用户输入 EUDAMED 当前正整数版本号的语义，导出 XML 时自动计算并提交 `当前版本 + 1`（不改写库中当前版本，不使用 `0` 绕过一致性检查）。
  - 预检拒绝逗号、分号、顿号等非法 EMDN 多码分隔符，保留原输入并提示使用空格分隔；导出时规范多余空白字符。
  - 导出结果、历史记录与 ZIP manifest 记录目标环境、XSD 版本、schema 包哈希与工具版本；旧历史记录保留原文件并标注未知环境。
  - 模板升级至 `v2.16`（中英文同步，兼容导入 `v2.15` 及更早受支持模板）；更新官方监控脚本（6 类官方文件 + `CountryEnum`/`NONEUCountryEnum` + 反斜杠 ZIP 安全解压）；在 GitHub Release 工作流新增独立 `validation` 门禁（强制安装 `lxml` 并执行全量 XSD 回归且禁止跳过）。
  - 固定官方 XSD 的 Git 字节保留策略，避免换行转换导致跨平台整包哈希检查误报。
  - 修复 Windows 路径排序导致同一 XSD 包哈希不一致、从而误阻断导出的问题；统一大小写敏感的路径分段排序，并增加 Windows 全量测试及强制 XSD 回归门禁。
  - 修复官方 ZIP 检查在 Windows 上误拒绝正常路径的问题，保留目录穿越防护；CI 日志统一使用 UTF-8，并纳入数据字典回归所需的官方参考文件，确保全量测试可从干净 checkout 运行。
  - **验证状态**：本地全量测试通过，升级审阅阶段的干净暂存快照测试 51 项通过；隔离数据目录下的模板导入、`DEVICE.POST` / `UDI_DI.PATCH` 预检与生成通过，生成 XML 经官方 XSD 校验通过。发布流程另行执行 Linux / Windows 全量测试、强制 XSD 回归及 Windows / Mac 构建检查。
  - **已知边界**：本工具暂不支持通过 `UDI_DI.PATCH` 显式删除远端已有 `Additional Description`，省略节点在远端的实际效果仍待 Playground 验证；本地预检非运行时 XSD 引擎校验。Windows / Mac 成品人工验收及 Playground 上传验收尚未完成，用户正式提交前须先在 Playground 验证。

## 1.0.7 - 2026-11-23

- Excel 明确填写的 Basic 注册对象类别与本地产品库不同时，导入页列出每个 Basic 的工作表、行号、原类别和新类别。用户可一次确认按 Excel 更新并导入，或取消整批导入。
- 修复重复导入 v2.14 或类别留空的 v2.15 时清掉已保存类别的问题。新 Basic 缺少必要类别、同一 Basic 在表内填写矛盾及不合法组合继续触发校验。

## 1.0.6 - 2026-11-20

- 模板 v2.15 新增 Basic 注册对象类别。MDR 器械可以保留 System / Procedure Pack 属性并输出完整 MDR 数据。独立 PR/SPP 使用生产者、医疗目的与对应 XML 结构。
- 兼容导入 v2.14。普通器械按法规解析，旧组合包保留待确认。Basic 分类冲突、无法归类及 PR 不适用的申报数据阻止生成。产品库无需批量改写。
- 按发送方拆分批量 XML，manifest 列出 actor 和依赖顺序。同一 Basic 的追加 UDI 文件须明确勾选 UDI_DI.POST。保留 PATCH version 和 BR-UDID-131 检查。Production XSD 仍为 3.0.30。
- 升级后请核对 EUDAMED 中既有 Basic 的实际注册类别，再重新生成受影响的 XML。虚构数据已通过本地预检与 Production XSD 校验，线上验收尚未完成。

## 1.0.5 - 2026-10-15

- 修复 BR-UDID-131（当前官方 RULE-00185）业务规则预检：System / Procedure Pack 或 Kit=TRUE（含 IVDR 和 IVDD Legacy）的每条 UDI-DI 必须填写 Additional Description；普通 Regulation / Legacy 器械仍可留空。
- 任意 UDI 描述有值时必须明确填写 Description Language，取消该字段的 EN 默认值。导入保留记录并显示红色错误；DEVICE.POST、UDI_DI.POST、UDI_DI.PATCH 导出前阻止缺项，PATCH 当前 version 检查保持不变。
- 修复 Excel 布尔 FALSE 被旧 Kit (IVDR) 别名覆盖、以及被预检误报为空白的问题；不修改用户 Kit 属性、不生成替代描述、不自动切换 POST/PATCH，也不声称检查远端重复记录。
- 模板保持 v2.14，更新中英文 Kit、UDI 描述和语言的条件必填说明及镜像模板。内部字段 key、行容量和 Production XSD 3.0.30 不变。
- 此为本地业务规则检查；XSD 结构校验通过与本地预检通过均不代表 EUDAMED Playground/Production 接受。

## 1.0.4 - 2026-09-18

- 依据 EUDAMED Production 2.15.0 §3.2 和 Playground 3.9 §3.2，移除 Orthopedic/Orthopaedic 特殊类型的模板选项。XSD 仍保留旧枚举，但不等于当前平台允许注册。
- 模板升级 v2.14，中英文说明同步；保留多行模板容量、现有数据和旧模板兼容性。
- 导入、模板迁移及已有数据库记录的导出预检识别骨科旧值（含 MDR/MDD/AIMDD 前缀及两种拼写），给出明确提示；禁止含该旧值的 Basic 注册/更新导出，不静默清空或改为其他类型。
- 保留软件和其余有效特殊类型；不更改官方 XSD 文件和器械风险分类规则。

## 1.0.3 - 2026-09-15

- 导入采用流式读取，只保留非空值及其数据类型、数字格式，减少模板预设空白单元格的内存构建；原文件不变。
- 导入提交后显示等待提示并阻止重复提交；完成后定位到结果区，保留本批次产品库和导出入口。
- 导入结果和导出预检按红色错误、黄色警告、绿色无问题区分，并显示数量，结果不会自动消失。

## 1.0.2 - 2026-09-15

- 修复检查更新及国内下载入口错误显示 Gitee 0.7 系列：改用 Gitee latest 接口；列表回退按版本号选择，不再假定首项最新。

## 1.0.1 - 2026-09-15

- Mac 主动取消保存不再误报“下载失败”，真正的下载错误仍显示提示。

- 修复 sessionStorage 筛选恢复逻辑在 POST 返回后重定向并丢失导出/预检结果的问题。
- 修复导出成功后不触发下载的问题：生成 XML/ZIP 后自动请求下载，结果及手动下载入口置于产品列表前；预检和校验失败不会触发下载。取消保存后可直接使用结果页按钮重试。
- 修复同一秒重复导出可能覆盖历史 XML/ZIP 的问题：每次导出使用独立随机文件标识，历史下载保持对应原文件。
- 导出任务在仅导出勾选记录且未选择产品时提示用户，避免空选提交。

## 1.0.0 - 2026-09-09

- 工具版本号升级到 `1.0.0`；模板继续使用 v2.13，Production XSD 基线继续使用 3.0.30。
- 修复上一版发布附件不完整：Release workflow 现在先在 GitHub `macos-15` Apple Silicon runner 构建并校验 `EUDAMED_Local_Beta_Mac_arm64.zip`，再与 Windows ZIP、中英文模板及 SHA-256 文件一起发布到 GitHub/Gitee Release；Mac 构建失败时不再创建仅含 Windows 包的不完整 Release。
- 修正 README 顶部和中英文版本历史仍显示 0.9.8 的问题，并补充 Mac 下载、系统要求、数据目录及未经 Apple 公证的首次启动说明。
- GitHub Actions 工作流升级到原生 Node.js 24 的官方 action 版本，移除强制以 Node 24 运行旧 Node 20 action 的过渡变量，避免 Windows Release 和官方文档检查出现 Node.js 20 弃用警告。

## 0.9.9 - 2026-09-08

- 修正 Market Information 和 Container Package 两个更新 service：按 Production 2.27.0 官方定义使用 `MARKET_INFO.PUT` / `PACKAGE_UDI.PUT`，XML recipient operation 由错误的 `PATCH` 改为 `PUT`；旧 `.PATCH` 本地链接仍自动兼容并规范化为 `.PUT`。
- 修正 Market Information 页面说明：`MARKET_INFO.PUT` 不能修改首次投放成员国；该标记必须与 EUDAMED 当前值一致，如需修改应使用 `UDI_DI.PATCH`。首页和导出页移除已为空的“暂未开放”区域。
- Mac 启动器禁止在已签名 `.app` 内生成 Python `__pycache__`，避免首次运行后应用包资源变化导致签名校验失效；Mac 构建同步刷新 SHA-256 校验文件。
- 旧版混合主表迁移遇到空白或无法识别的 Applicable Legislation 时，不再允许该行直接写入产品库；迁移报告会明确提示并保留待修正行，避免把法规不明的 IVDD/IVDR 或 MDD/MDR 数据误当成目标表法规。
- 新增 Original manufacturer：支持注册/UDI 更新 XML 中携带制造商 SRN 或组织名称、国家、邮编、城市、街道、门牌号；新增官方 `PRODUCT_DESIGNER.PUT` 独立更新服务及响应识别。按官方 `SAMPLE_DTX_UDI_015.01/02.xml` 和生产 XSD 3.0.30 实现。
- 对 SRN/组织信息冲突、地址不完整、非法 SRN、旧内部 Product Designer ID、空白独立更新和暂不支持的 PR/SPP 路径阻止导出，避免静默丢字段。组织名称语言为 ANY；本版不提供组织联系人字段或删除原始制造商操作。
- 模板升级 v2.13，中英文主表新增组织地址字段和说明，保留旧模板迁移兼容。
- Mac 更新为同版 0.9.9：打包当前中英文模板，补齐文件选择和下载保存，持续读取服务日志，使用独立端口启动随包后端，避免连接旧版本服务；仍需本机 Python 3（建议 3.10+）。构建输出本机架构 ZIP，使用本地 ad-hoc 签名，未作 Apple 公证。
- Windows 构建补齐 openpyxl/et_xmlfile 构建依赖，检查编译和 PyInstaller 退出码，避免失败后打包旧产物。两平台缩小资源范围为运行所需 Python 模块、模板和生产 XSD，不携带完整审计目录或客户资料。

## 0.9.8 - 2026-08-14

- 修复旧 v2.11 Legacy Device 已有合法 B-/D- EUDAMED 标识对时，迁移到 v2.12 后因缺少 `Local - Record ID` 而无法导入的问题；`existing_eudamed_pair` 已通过格式、配对和校验字符验证后可直接使用正式 B-/D- 编码关联，首次生成标识的无 UDI-DI 路径仍要求填写本地记录键。
- 产品库和导出页新增按 `import_id` 导入批次筛选；导入完成页可一键查看或导出本次 Excel 的全部 UDI-DI，历史记录继续保留，不会自动清空。
- 产品库和导出选择表新增分页、每页数量、当前显示范围与总匹配数量；默认每页 200 条，可切换 50/100/200/500。
- “导出全部筛选结果”现在完整透传导入批次及其他筛选条件并使用全部匹配记录，不受当前页面显示数量限制。
- 导入结果页补充累计式产品库说明，明确相同 UDI-DI Code 更新、不同 Code 新增，以及 Created / Updated / Unchanged 不代表清空历史库。
- 修复模板迁移时旧主表内嵌 Clinical Size / Annex XVI Purpose 与原有关联 sheet 同时存在会互相覆盖的问题；现在两类来源均按独立行保留。
- 修复 Excel 导入层提前删除 `Legacy - EUDAMED DI Input` 首尾空格的问题；现在原始主体会原样进入官方字符校验，非法空格将阻止标识计算。
- 模板升级到 `EUDAMED_Template_v2.12.xlsx` / `EUDAMED_Template_v2.12_EN.xlsx`；工具版本保持 `0.9.8`。
- v2.12 主录入区由两个混合 sheet 拆分为 `MDR`、`MDD_AIMDD`、`IVDR`、`IVDD`；法规、风险等级和 Device Type 下拉按 sheet 限定，Legacy 专属列只在 `MDD_AIMDD` / `IVDD` 显示。历史 `MDR_MDD` / `IVDR_IVDD` 仍可直接导入和迁移。
- 修复旧模板稀疏行迁移后，规范化回写仍使用源行号而产生伪重复记录的问题；现在使用源 sheet/行到目标 sheet/行的显式映射。
- 修复 Legacy 已有 UDI-DI 时规范化副本把本地 Basic 关联键覆盖为 `B-<UDI-DI>`、导致证书/CMR 关联失效的问题；本地 Basic 键和相关引用现在保持一致，最终 EUDAMED DI 写入锁定结果列。
- 修复 MDD + System/Procedure Pack 被错误送入 Legacy 标识生成流程的问题；System/Procedure Pack 仅按 MDR Regulation Device 处理。
- 修复 Legacy EUDAMED DI 主体首尾空格被静默删除的问题；制造商输入现在按原字符校验，空格等不在官方字符表中的字符会阻止计算。
- 新增统一 Legacy identifier resolver。MDD/AIMDD/IVDD 通过 `Legacy - Has Assigned UDI-DI?` 明确选择路径；导入、预检与 XML exporter 共用同一解析结果。
- Legacy 没有 UDI-DI 时，工具按官方区分大小写字符表、从右向左质数权重、模 1021 和双校验字符映射生成配对的 `B-` EUDAMED DI 与 `D-` EUDAMED ID；制造商仍负责确定 1–21 字符的唯一主体。
- 支持重新验证已有 B-/D- 对；输入主体与已有标识不一致、校验字符错误、B/D 后缀不配对、非法字符、空主体或超过 21 字符时阻止该主表行入库，不静默覆盖。
- 所有关联 sheet 新增 `Local - Record ID`。导入先建立本地键到最终 B-/D-/UDI-DI 的映射；本地键与正式编码冲突或无法解析时，该关联行不入库。
- 导入结果展示 Legacy 标识生成方式及最终标识，并可下载不覆盖上传原件的 `NORMALIZED_EUDAMED_Template_v2.12_<timestamp>.xlsx`，回写最终标识与关联作为审计副本。
- 产品库和详情页展示 Legacy 路径、EUDAMED DI 与 EUDAMED ID；数据库 payload 保存 `derived_from_udi`、`generated_from_input` 或 `existing_eudamed_pair` 生成方式。

- 修复 MDD/AIMDD/IVDD Legacy Device 已有 UDI-DI 时的 EUDAMED DI 输出：XML 现在自动派生 `B-<UDI-DI>`，并将 Basic/EUDAMED DI issuing entity 固定为 `EUDAMED`。
- UDI-DI identifier 继续保留原始 UDI-DI 和真实发码机构（例如 `GS1`），其 `basicUDIIdentifier` 同步引用派生的 `B-<UDI-DI>` + `EUDAMED`。
- Legacy `DEVICE.POST` 改为按派生 EUDAMED DI 分组；即使多条记录误用了同一个模板 Basic 值，也不会把不同 Legacy UDI-DI 错误合并到同一个 Device。
- 导入和导出预检会提示模板 Basic 字段在上述场景仅作本地关联、不会原样输出，避免 `basicUdi.code` 格式或校验位错误。
- MDR/IVDR Regulation Device 与 PR/SPP 不进入 Legacy 生成流程；误填 Legacy 专属字段会提示，现有 XML 语义保持不变。
- 修复旧校验器把 DI 代码错误限制为“8-50 位字母数字”的问题；现按官方 XSD `stringXSType` 接受 1-120 个字符，因此 EUDAMED 分配的 `B-` / `D-` 标识及含连字符、下划线的官方值不再被误报。
- 修复 Data Dictionary 审计报告重建时丢失 `FLD-UDID-174`（`udidi:website`）、Quantity of Device 和 Containing Latex 映射说明，并清除过时的 v2.7 模板字样。

## 0.9.7 - 2026-07-22

- 默认模板升级为 `EUDAMED_Template_v2.11.xlsx` / `EUDAMED_Template_v2.11_EN.xlsx`。
- 将旧字段 `UDI - eIFU URL` 修正为官方口径 `UDI - Additional Information URL / eIFU webpage`：该列对应官方 `FLD-UDID-174 - URL for additional information`，导出到 DTX XML 的 `udidi:website`。
- 保留旧模板安全兼容：直接导入旧表头 `UDI - eIFU URL` 或旧数据库导出时不会自动输出，因为 0.9.6 模板曾明确该字段不输出到 XML；只有用户主动使用“迁移模板”功能时，迁移工具才会把旧 eIFU URL 复制到 `UDI - Additional Information URL / eIFU webpage`，并在 Migration Report 和网页迁移结果中记录源行号、UDI-DI、旧 URL 和冲突处理结果。
- 如果同一条 UDI-DI 同时填写 `Public Website` 和 `URL for additional information` 且两者不同，导出预检会提示 EUDAMED DTX 只有一个 website/XML 字段，工具将优先输出 `Public Website`。
- README、How to Use、Glossary 和字段映射审计同步修正，不再把 eIFU 页面入口误称为独立 EUDAMED DTX 字段。

## 0.9.6 - 2026-07-14

- 新增英文版模板 `EUDAMED_Template_v2.10_EN.xlsx`，字段结构、sheet 名称、下拉、锁定规则和导入兼容性与中文模板完全一致；仅第 2 行说明、How to Use、Glossary、Critical Warning Glossary 等用户说明改为英文。
- 中文模板 `EUDAMED_Template_v2.10.xlsx` 继续保留为中文界面默认模板；英文界面默认下载英文模板，帮助页同时提供中英文模板下载按钮。
- Template Guide 英文界面改为显示英文字段说明，方便海外用户直接按网页指南填写。
- Windows 打包和 GitHub/Gitee Release 附件增加英文模板，便于海外用户单独下载。
- 修复英文说明按字段名复用造成的语义错误：Basic UDI-DI 附加描述、药物物质字段和各明细 sheet 现在按所在列显示准确英文说明。
- 英文 How to Use 补齐为与中文相同的 21 个章节，并同步市场信息更新、包装层级、Clinical Sizes、Annex XVI、证书和当前不输出字段等提示。
- 启用 Excel 下拉单元格的输入提示和无效值阻止提示；英文网页详情页同时显示英文字段说明，英文版本状态改为 `Public Beta`。

## 0.9.5 - 2026-07-01

- 默认模板升级为 `EUDAMED_Template_v2.10.xlsx`，将 UDI-PI 类型字段（Lot/Batch、Expiration Date、Manufacturing Date、Serial Number、Software Identification）从通用必填改为条件适用，避免 IVDD/MDD/AIMDD Legacy 产品被错误要求填写。
- 修复旧 validator：`PI Lot/Batch Number` 和 `PI Expiration Date` 不再作为所有 UDI-DI 的通用必填字段；IVDD 产品留空不再报“必填字段缺失”。
- 修复 Legacy Device XML 输出：MDD/AIMDD/IVDD 不再输出 `productionIdentifier`；若旧数据中填写了 UDI-PI 类型，导出预检会提示这些值仅本地保留、不会写入 XML。
- 调整发布流程：Gitee Release 镜像改为尽力同步，50MB Windows ZIP 上传超时不再导致 GitHub 主 Release 失败；帮助页下载逻辑也避免把模板附件误当作 Windows ZIP。

## 0.9.4 - 2026-06-11

- 默认模板升级为 `EUDAMED_Template_v2.9.xlsx`，将 Trade Names、Market Info、Package Info、Critical Warnings、Storage Conditions 等高频一对多明细表扩展到第 10000 行；主表和低频明细表保持第 3000 行，兼顾容量和 Excel 性能。
- 强化 Trade Names 说明：同一商品名不限定具体语言时应选择 `ANY`，不需要为 27 种官方语言重复建立 27 行；只有不同语言确有不同商品名/译名时才逐语言填写。
- 优化导入性能：导入器按最后一行真实数据扫描，不再被模板预设样式行拖慢。

## 0.9.3 - 2026-06-10

- 修复 MDR/IVDR UDI-DI XML 中 `deviceMarking` 与 `baseQuantity` 的 XSD sequence 顺序：Direct Marking / Unit of Use DI 与 Quantity of Device 同时填写时不再因元素顺序被官方 XSD 拒绝。
- 修复 System / Procedure Pack（PR/SPP）UDI-DI XML 结构：不再输出官方 `PRUDIDIDataType` 不允许的 `numberOfReuses`、`marketInfos`、`deviceMarking`、`baseQuantity`、`latex`、`reprocessed` 等字段。
- 对 PR/SPP 中填写了官方 XML 不支持输出的 UDI-DI 字段增加导出预检 warning，明确这些值仅本地保留，不会写入 XML。
- 增加 Device Certificates 的 Notified Body ID / NANDO ID 格式提示：导入时拦截非 4 位数字，导出预检提示旧库中的无效 NB ID，避免官方 XSD 才报错。
- 扩展官方 XSD 回归测试，覆盖 PR/SPP 正常通过和 `deviceMarking` + `baseQuantity` 共存场景，防止顺序/结构问题复发。

## 0.9.2 - 2026-06-05

- 概览首页新增轻量更新提示：检测到 GitHub/Gitee 有新版本时引导用户到帮助页下载，检查结果缓存 12 小时以避免频繁请求。
- 旧模板导入/迁移增加 v2.7 字段风险提示：自动归一 Special Device Type / Substance Type 时显示 warning，无法归一时继续报错，提醒用户重点核对 v2.6-v2.7 后变化字段。
- 修复 Special Device Type 归一警告误报：当前模板下拉值（`代码 - 标签` 格式）剥离为代码属正常操作，不再误报「已自动归一」；只有真正的旧写法/别名才提示核对。
- 修正 Maximum number of reuses 导出逻辑：一次性使用器械始终按官方 XSD 输出 `0`；可重复使用但未声明最大重复使用次数时输出 `-1`，不再默认输出 `1`；模板说明同步补充 `0 / -1 / 正整数` 的填写规则。
- 新增必填布尔字段留空提示（同类问题）：Implantable、Active Device、Measuring Function 等官方必填布尔留空时仍按 false 输出，但导出预检会按法规给出 warning「该字段留空，将按 false 处理，请确认」，避免漏填被无声声明为 FALSE。
- 默认模板升级为 `EUDAMED_Template_v2.8.xlsx`：IVDR/IVDD 主表新增人源/动物源字段，Market Info 明确同一 UDI-DI 多国家应逐行填写。
- 修复 IVD 字段适用性：IVDR/IVDD 不再要求 `Containing Latex`，`New Device (IVDR)` 仅 IVDR Regulation Device 输出，Legacy Device 不再输出 `baseQuantity`。

## 0.9.1 - 2026-06-04

- 默认模板升级为 `EUDAMED_Template_v2.7.xlsx`，把 `Basic - Special Device Type` 改为法规专属官方枚举下拉。
- `CMR Substances / Substance Type` 改为当前工具可安全输出的 5 类下拉，并在导入/导出预检中拦截不支持类型。
- `Basic - Is Suture/Staple/Filling/Brace (IIb Implant)` 改为 TRUE/FALSE 下拉，并在导入/导出预检中拦截非布尔值。
- 导入器、导出器和模板迁移工具增加旧值兼容：可识别 `CODE - label`、官方 code 以及部分旧模板英文标签。
- How to Use、Glossary、README、字段映射审计和打包/Release 配置同步到 v2.7 / 0.9.1。
- 启动健壮性修复：8765 端口被占时自动改用 8766-8776 第一个可用端口，并让浏览器打开真正绑定到的地址（不再固定打开打不开的 8765）。
- 新增启动日志 `local_beta_data/logs/run.log`，记录端口选择与启动成功/失败；无控制台打包版崩溃也能事后排查。
- 启动彻底失败（无可用端口等）时在程序目录写出「启动失败_STARTUP_ERROR.txt」，并在 Windows 上弹原生消息框，提示可能的端口占用 / 防火墙拦截原因。

## 0.9.0 - 2026-06-03

- 默认模板升级为 `EUDAMED_Template_v2.6.xlsx`，新增 `Clinical Sizes` 和 `Annex XVI Purposes` 明细表。
- 支持 MDR UDI-DI 输出结构化 `clinicalSizes`，包含 Range / Value / Text 三种 precision、Clinical Size Type、Measure Unit 和 OTHER 描述规则。
- 支持 MDR Annex XVI 非医疗目的产品输出 `annexXVINonMedicalDeviceTypes`，一个 UDI-DI 可填写多个 Non-Medical Device Type。
- 统一 Kit 模板字段：旧 `Basic - Kit (IVDR)` 迁移到 `Basic - Is it a Kit`；导出时按当前 XSD 在 IVDR / IVDD kit 路径输出，不向 MDR/MDD 强行写入无安全位置的节点。
- 迁移工具支持把旧 Clinical Size Value/Unit、旧 Purpose Other Than Medical 布尔值和旧 Kit 字段搬到 v2.6 结构，并在 Migration Report 中提示需要人工补充的字段。
- 模板、README、字段映射审计报告和打包脚本同步到 v2.6；`eIFU URL`、`Public Email`、`Product Designer` 等仍明确标注为当前不输出到普通 UDI-DI XML。

## 0.8.0 - 2026-06-02

- 新增首次使用快速开始卡和一键载入 / 清除示例数据；示例记录在产品库、导出页和详情页有醒目标识，导出预检会提示不要上传到 EUDAMED。
- 导出页新增 service 人话名和“我该选哪个 service”向导，帮助法规人员区分新注册、追加 UDI-DI、Basic 更新、UDI-DI 更新、市场信息更新和包装结构更新。
- 新增模板指南页，自动从当前 template schema 展示主表和明细表每个字段的说明、示例和必填状态。
- 导入页改为上传控件置顶，填写须知默认折叠；产品库、导出页、历史页增加更明确的空状态引导。
- 新增术语 tooltip、EUDAMED response XML 解析页、只重导被拒记录入口，并在 bulk upload 指引中提醒保存官方 response。
- 检查更新结果同时展示 GitHub / Gitee 下载入口；Windows 打包默认使用无控制台模式，并通过网页“退出工具”关闭本地服务。
- 反馈错误 / 发送测试结果与 EUDAMED response 解析页增加互相跳转和邮件引导，明确要求附上官方 response XML。
- 默认模板升级为 `EUDAMED_Template_v2.5.xlsx`，强化 Market Info、Package Info、Critical Warnings、Storage Conditions、CMR、证书和 Trade Names 明细表的条件必填说明。
- 版本展示从“内测版”调整为“公开测试版 / Public Beta”，适合对外发给企业试用，但仍保留非官方和正式提交前 Playground 验证提示。

## 0.7.2 - 2026-06-01

- 帮助页下载/更新区新增 Gitee Releases 国内镜像入口，用户可在 GitHub 访问失败时使用 Gitee 下载 Windows ZIP 和模板。
- 检查更新逻辑新增 Gitee 回退：优先读取 GitHub Releases API，GitHub 网络失败、限流或不可达时自动尝试 Gitee Release API。
- 更新结果显示来源 GitHub / Gitee；若使用 Gitee 回退，会提示 GitHub 检查失败原因。
- 发布流程文档补充 GitHub + Gitee 双发布与检查更新回退说明。

## 0.7.1 - 2026-06-01

- 修复产品库和导出任务页面的全选 / 取消勾选按钮失效问题。
- 修复导出任务页面在切换页面后丢失 service、筛选条件和已勾选记录的问题。
- 增加导出任务页面状态保留：已选择的 service、selection mode 和 record_ids 会保存在 URL / 浏览器会话中，返回导出页时自动恢复。

## 0.7.0 - 2026-05-31

- 新增 `MARKET_INFO.PATCH` service，支持为已注册 UDI-DI 独立更新市场国家、开始/结束日期和首次投放成员国。
- 新增 `PACKAGE_UDI.PATCH` service，支持为已注册 UDI-DI 独立更新 container package / 包装层级结构。
- 导出页 service 下拉和帮助指引开放 Update market information、Update container package，并保留 Update product original manufacturer 为暂未开放。
- 两个新增 PATCH service 复用现有 300 条拆分、ZIP manifest 和导出历史逻辑；不要求 EUDAMED version 字段。

## 0.6.1 - 2026-05-31

- 优化产品库 freshness 过滤，避免重复全表扫描。
- 改进产品库导出入口：先选择 service，再明确导出勾选记录或全部筛选结果。
- 导出页通过 URL 保留勾选记录和筛选模式，刷新后不丢选择。
- 合并帮助页下载/更新与检查更新区块，并修正本地版本高于 GitHub release 时的提示。
- 错误反馈说明增加 EUDAMED response XML 附件要求。

## 0.6.0 - 2026-05-31

- 新增跨记录一致性提示：Manufacturer SRN、Reference Number、EMDN/Risk Class、父子 Basic/UDI 关系出现可疑漂移时给出 warning/info。
- 新增导出新鲜度：区分从未导出、导出后有更新、已导出且未变化，并支持产品库按导出状态筛选。
- 增强证书预检：已填写 Device Certificates 时，检查 Certificate Type 是否明显匹配当前法规和风险等级。
- 详情页新增单条记录导入变更历史，便于追溯某条 Basic UDI-DI / UDI-DI 是在哪次 Excel 导入中新增或更新。
- 帮助页新增 Windows 下载/更新说明、EUDAMED bulk upload 操作步骤和邮件错误报告入口；检查更新支持 GitHub prerelease fallback。

## 0.5.0 - 2026-05-25

- 新增 `Device Certificates` sheet，按 Basic UDI-DI 采集 product certificate 信息。
- 支持在 `DEVICE.POST` / `Basic_UDI.PATCH` 的 Basic UDI-DI XML 中输出 `deviceCertificateLinks`。
- 新增高风险 / legacy 证书信息预检 warning：MDR Class III/部分 IIb、IVDR D/C/部分 B、MDD/AIMDD/IVDD 无证书信息时提示人工确认。
- 移除主表孤立的 `Basic - Certificate Number` 字段，避免误导为单一证书号即可提交。
- 模板、README 和网页导出指引增加 NB / product certificate validation 说明。

## 0.4.2 - 2026-05-22

- 修正 GitHub Releases API 返回 404 时的提示：显示“仓库尚未发布版本”，不再误判为断网。
- 更新 template 特殊下拉值说明：`ANY` language、`CW999`、`SHC099`、`EL`、`EUDAMED`、`IFA`。
- 标注当前收集但尚未输出 XML 的复杂字段，避免用户误以为填写后一定提交到 EUDAMED。
- 新增 GitHub Actions 官方文档/XSD 更新监控脚本，发现官方资料变化时生成报告并创建 issue。
- 新增 Data Dictionary 字段映射审计报告，作为后续补充 XML 字段输出的依据。
- 新增网页端“迁移模板”工具：把旧版/已填写的 EUDAMED template 搬到当前 v2.4 模板，并生成 Migration Report。

## 0.4.1 - 2026-05-21

- 更新 Trade Name 语言规则：`UDI - Trade Name Language` 和 `Trade Names` sheet 的 `Language` 下拉允许 `ANY`，符合官方 `LanguageEnum`。
- 修正 Trade Names 导入校验：不再禁止 `ANY`，只要求填写官方语言代码或 `ANY`。
- 更新 Market Info 规则说明和校验：同一 UDI-DI 可有多个 made available 国家，但 `Originally Placed on Market` 必须且只能有一个 `TRUE`。
- 更新国家代码规则：希腊使用 XSD 官方代码 `EL`，并保留对旧输入 `GR` 的导出映射。
- 重新生成 `EUDAMED_Template_v2.4.xlsx` 和工具包内默认模板。

## 0.4.0 - 2026-05-21

- 将工具自身版本拆分为 `TOOL_VERSION` 和 `TOOL_VERSION_LABEL`，为后续 GitHub Releases 检查更新做准备。
- 增加帮助页“检查更新”模块，支持 GitHub Releases API；未配置时安全显示“未配置更新源”。
- 增加 EUDAMED bulk upload 300 条限制提示和自动拆分逻辑。
- 支持 `DEVICE.POST` 超过 300 条时按 Basic UDI-DI 分组，并为同一 Basic 后续批次生成依赖的 `UDI_DI.POST`。
- 更新官方 XSD 到 production `3.0.30`，导出 XML 的 message version 跟随本地 XSD fixed version。

## 0.3.x - 2026-05

- 新增本地网页端工作流：导入 Excel、产品库管理、service 向导、预检、XML 导出、导出历史。
- 新增 v2.4 Excel template：`MDR_MDD` / `IVDR_IVDD` 主 sheet，独立 `Trade Names`、`Market Info`、`Package Info`、`Critical Warnings`、`Storage Conditions`、`CMR Substances` sheet。
- 增加 Legacy Device / EUDI 新上传路径，支持 MDD、AIMDD、IVDD。
- 增加 Windows 打包脚本和内测交付说明。
