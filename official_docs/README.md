# official_docs

这里存放 EUDAMED 官方技术资料和本地 XML 校验用 XSD。

## 关键文件

| 路径 | 用途 |
| --- | --- |
| `XSD_schemas_production_3.0.30.zip` | 历史 Production XSD 原始包 |
| `unpacked/xsd_production/` | Production 3.0.36.2，测试从 service/Message.xsd 加载实际模式 |
| `UDI_Devices_business_rules.pdf` | UDI Devices 业务规则 |
| `UDI_Devices_data_dictionary.xlsx` | 历史数据字典 2.25.0 |
| `UDI_Devices_data_dictionary_2.36.0.xlsx` | 当前字段审计使用的 Production 字典，脚本校验 SHA-256 |
| `UDI_Devices_enumerations.pdf` | 官方枚举说明 |
| `DTX_for_EOs_services_definition.pdf` | DTX service 定义 |
| `EOs_XML_samples.zip` | 官方 XML samples |

工具使用 Production XSD `3.0.36.2`。本地核对来源为 2026-12-21 的 Production 快照，原始 ZIP 位于本机 `checks/2026-12-21_dual-env-recheck/downloads/production/XSD_schemas.zip`，快照目录不随应用分发。当前规则应对照[欧委会技术文档](https://webgate.ec.europa.eu/eudamed-help/en/documentation/technical-documentation.html)相应版本。

保留 `unpacked/xsd_production/`。网页端检查版本及文件完整性。自动化测试另行使用 XSD 验证 XML 结构。两者均不能替代 Playground 业务验收。
