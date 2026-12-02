# SCHEMA v0.1 — 酸铜填充数据字段表

一行数据 = 一条「配方 × 工艺 × 几何」实验记录（同一篇文献有多个实施例的，拆多行）。
所有浓度、尺寸按下表统一单位记录；原文单位不同的，换算后入库并在 `notes` 注明原值。

## A. 出处层（必填，缺一不入库）

| 字段 | 说明 |
|---|---|
| `record_id` | 记录号，如 `CN113046796A-E3`（公开号-实施例号） |
| `source_type` | `paper` / `patent` / `thesis` |
| `source_id` | DOI 或专利公开号 |
| `source_locator` | 原文定位：页码 / 实施例号 / 表号 |
| `assignee_or_first_author` | 专利申请人或论文第一作者 |
| `year` | 公开年 |
| `evidence_quote` | 支撑关键数值的原文句（抽取时强制附带，供回查） |

## B. 公共层 — 浴与添加剂

| 字段 | 单位/口径 |
|---|---|
| `cuso4_g_l` | 以 CuSO₄·5H₂O 计，g/L；原文以无水盐或 Cu²⁺ 计的在 notes 注明并换算 |
| `h2so4_g_l` | g/L（原文 mL/L 浓硫酸按密度 1.84、98% 换算，注明） |
| `cl_ppm` | Cl⁻，ppm (mg/L) |
| `suppressor_chem` | 抑制剂化学身份（如 PEG-8000、PPG、EO/PO 共聚物）；只知商品名的填商品名并在 `additive_identity_status` 标 `trade_name_only` |

> **功能归属纪律（2026-12-02 定，v2 起执行）**：抑制剂/加速剂/整平剂三个角色字段只收录原文明确标注功能的物质。原文只给物质名称、未标功能的，记入 `other_additives`（格式「名称@浓度 单位」），功能留空待后续独立推断步骤处理（推断结果另行标注、绝不回填事实层）。理由：专利常只写「加入某物质」而不说它是哪一剂，凭化学常识猜功能会污染数据。
| `suppressor_conc` | 浓度 + 单位写在 `suppressor_conc_unit`（ppm / mg/L / mL/L） |
| `accelerator_chem` | 加速剂化学身份（如 SPS、MPS、DPS）；同上规则 |
| `accelerator_conc` | 同上 |
| `leveler_chem` | 整平剂化学身份（如 JGB、健那绿、某阳离子染料）；同上规则 |
| `leveler_conc` | 同上 |
| `other_additives` | 其他组分，自由文本（名称+浓度） |
| `additive_form` | `working_bath`（工作液浓度）/ `concentrate_recipe`（浓缩液配制配方）— **必选其一，防口径混淆** |
| `additive_identity_status` | `chemical_known` / `trade_name_only` / `unknown` |

## C. 公共层 — 工艺

| 字段 | 单位/口径 |
|---|---|
| `temperature_c` | °C |
| `current_mode` | `DC` / `pulse` / `pulse_reverse` / `periodic_reverse` |
| `current_density_asd` | A/dm²（原文 A/m²、mA/cm² 换算：1 ASD = 100 A/m² = 10 mA/cm²） |
| `pulse_params` | 脉冲时填：正/反向电流、占空比、频率，自由文本 |
| `plating_time_min` | min |
| `agitation` | `none` / `air` / `jet` / `rotation` / `ultrasonic` / 其他，原文没写留空 |
| `flow_or_rpm` | 流速或转速原值+单位，自由文本 |
| `anode` | 阳极类型（如含磷铜），没写留空 |

## D. 应用层（按 `application` 选填对应组）

公共字段：`application` ∈ `damascene` / `tsv` / `tgv` / `pcb_via`；`substrate`；`seed_layer`（种子层材料与制法）；`feature_type`（trench / blind_via / through_hole）。

| 字段 | 适用 |
|---|---|
| `feature_width_nm` | 大马士革：沟槽/孔宽，nm |
| `hole_diameter_um` | TSV/TGV/PCB：孔径，µm |
| `depth_um` | 孔深或基板厚，µm |
| `aspect_ratio` | 深宽比（原文给或由深/径计算，计算的在 notes 标 `calc`） |

## E. 结果层

| 字段 | 说明 |
|---|---|
| `fill_result` | `void_free` / `void` / `seam` / `conformal` / `dog_bone` / `not_reported` |
| `fill_time_or_rate` | 填充时间或沉积速率，原文值+单位 |
| `thickness_um` | 表面镀层厚度，µm |
| `uniformity` | 均匀性原文表述（数值或定性） |
| `roughness` | 粗糙度原文值（Ra/Rq + 数值），没测留空 |
| `other_results` | 硬度、应力、晶粒/孪晶等其他结果，自由文本 |

## F. 质量层

| 字段 | 说明 |
|---|---|
| `missing_fields` | 本条缺失的关键字段清单（分号分隔） |
| `data_quality` | `A` 实施例全量数据 / `B` 权利要求范围值 / `C` 二手汇编未回原文（C 不得用于定量结论） |
| `notes` | 换算说明、矛盾点、审核备注 |

## 换算与判定规则

- 电流密度一律 ASD；浓度一律按上表口径，换算过程留痕于 notes。
- 专利的「权利要求范围」与「实施例实测值」分行记录：实施例 `data_quality=A`，范围值 `=B`。
- 同一专利族（CN/US/WO 同发明）只保留一行主记录，其余公开号记入 notes。
